#!/usr/bin/env python3
"""Validate local pages, assets, navigation, and editable data files."""

from __future__ import annotations

from html.parser import HTMLParser
import json
from pathlib import Path
import sys
from urllib.parse import urlparse
from xml.etree import ElementTree


ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "research.html", "people.html", "publications.html", "news.html", "join.html"]
NAV_TARGETS = {"research.html", "people.html", "publications.html", "news.html", "join.html"}


class LinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.links: list[str] = []
        self.sources: list[str] = []
        self.images: list[tuple[str, str | None]] = []
        self.heading_levels: list[int] = []
        self.has_main = False
        self.has_skip = False
        self.title_seen = False
        self.in_title = False

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.append(values["href"])
            if values["href"] == "#main-content":
                self.has_skip = True
        if tag in {"img", "script"} and values.get("src"):
            self.sources.append(values["src"])
        if tag == "img":
            self.images.append((values.get("src", ""), values.get("alt")))
        if tag in {"h1", "h2", "h3", "h4", "h5", "h6"}:
            self.heading_levels.append(int(tag[1]))
        if tag == "link" and values.get("href"):
            self.sources.append(values["href"])
        if tag == "main" and values.get("id") == "main-content":
            self.has_main = True
        if tag == "title":
            self.in_title = True

    def handle_data(self, data):
        if self.in_title and data.strip():
            self.title_seen = True

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False


class StaticYearParser(HTMLParser):
    """Detect empty publication year accordions if any are added to HTML."""

    def __init__(self) -> None:
        super().__init__()
        self.depth = 0
        self.current_items: int | None = None
        self.empty_groups = 0

    def handle_starttag(self, tag, attrs):
        classes = set((dict(attrs).get("class") or "").split())
        if self.current_items is not None:
            self.depth += 1
            if "publication-item" in classes:
                self.current_items += 1
        elif tag == "details" and "year-group" in classes:
            self.current_items = 0
            self.depth = 0

    def handle_endtag(self, tag):
        if self.current_items is None:
            return
        if self.depth == 0 and tag == "details":
            if self.current_items == 0:
                self.empty_groups += 1
            self.current_items = None
        else:
            self.depth = max(0, self.depth - 1)


def local_target(value: str, page: Path) -> Path | None:
    parsed = urlparse(value)
    if parsed.scheme or parsed.netloc or value.startswith(('#', 'mailto:', 'tel:')):
        return None
    clean = parsed.path
    if not clean:
        return None
    return (page.parent / clean).resolve()


def main() -> int:
    errors: list[str] = []
    for page_name in PAGES:
        page = ROOT / page_name
        if not page.exists():
            errors.append(f"Missing page: {page_name}")
            continue
        parser = LinkParser()
        document = page.read_text(encoding="utf-8")
        if "assets/style.css?v=20261122-12" not in document:
            errors.append(f"{page_name}: stylesheet cache version is inconsistent")
        if "assets/site.js" in document and "assets/site.js?v=20261121-6" not in document:
            errors.append(f"{page_name}: script cache version is inconsistent")
        if page_name != "index.html" and 'class="eyebrow"' in document:
            errors.append(f"{page_name}: internal page eyebrow label should be removed")
        parser.feed(document)
        if not parser.has_main or not parser.has_skip or not parser.title_seen:
            errors.append(f"{page_name}: missing title, main target, or skip link")
        if parser.heading_levels.count(1) != 1:
            errors.append(f"{page_name}: page must contain exactly one h1")
        for previous, current in zip(parser.heading_levels, parser.heading_levels[1:]):
            if current > previous + 1:
                errors.append(f"{page_name}: heading hierarchy skips from h{previous} to h{current}")
        for source, alt in parser.images:
            if alt is None:
                errors.append(f"{page_name}: image is missing alt text: {source}")
            elif Path(source.split("?", 1)[0]).name.casefold() == alt.casefold():
                errors.append(f"{page_name}: image alt text must not be a filename: {source}")
        nav_links = {link for link in parser.links if link in NAV_TARGETS}
        if nav_links != NAV_TARGETS:
            errors.append(f"{page_name}: incomplete primary navigation")
        for value in parser.links + parser.sources:
            target = local_target(value, page)
            if target and not target.exists():
                errors.append(f"{page_name}: broken local reference {value}")

    cname = ROOT / "CNAME"
    if not cname.exists() or cname.read_text(encoding="utf-8").strip() != "beheralab.com":
        errors.append("CNAME must contain beheralab.com")

    people = json.loads((ROOT / "data" / "people.json").read_text(encoding="utf-8"))
    if len(people.get("groups", [])) != 3 or len(people.get("alumni", [])) != 1:
        errors.append("People data is missing required groups or alumni")
    principal_investigator = people.get("principal_investigator", {})
    required_pi_identity = {
        "name": "Piush Behera",
        "role": "Assistant Professor",
        "affiliation": "Materials Science and Engineering, UCLA",
        "image": "assets/piush-behera.webp",
    }
    for key, value in required_pi_identity.items():
        if principal_investigator.get(key) != value:
            errors.append(f"PI profile is missing the required {key.replace('_', ' ')}")
    required_pi_details = {
        "email": "pbehera@seas.ucla.edu",
        "office": "Engineering V — 2121E",
        "mailing_address": [
            "UCLA Samueli School of Engineering",
            "Department of Materials Science and Engineering",
            "410 Westwood Plaza, 2121E Engineering V",
            "Los Angeles, CA 90095-1595",
        ],
    }
    for key, value in required_pi_details.items():
        if principal_investigator.get(key) != value:
            errors.append(f"PI profile is missing the required {key.replace('_', ' ')}")
    expected_training = [
        "Postdoctoral Research, Research Laboratory of Electronics, Massachusetts Institute of Technology, 2024–2026",
        "Ph.D., Materials Science and Engineering, University of California, Berkeley, 2024",
        "B.S., Materials Science and Engineering, University of Illinois Urbana-Champaign, 2019",
    ]
    if principal_investigator.get("training") != expected_training:
        errors.append("PI training is missing or not in reverse chronological order")
    expected_pi_links = ["Google Scholar", "LinkedIn"]
    if [link.get("label") for link in principal_investigator.get("links", [])] != expected_pi_links:
        errors.append("PI profile must visibly offer Google Scholar and LinkedIn links")
    if "previous_appointment" in principal_investigator:
        errors.append("PI data still contains the obsolete previous appointment field")
    expected_member_counts = {
        "postdoctoral-researchers": 1,
        "graduate-student-researchers": 4,
        "undergraduate-researchers": 1,
    }
    actual_member_counts = {
        group.get("id"): len(group.get("people", [])) for group in people.get("groups", [])
    }
    if actual_member_counts != expected_member_counts:
        errors.append("Current-member group counts do not match the expected roster")
    expected_group_headings = [
        "Postdoctoral Researchers",
        "Graduate Student Researchers",
        "Undergraduate Researchers",
    ]
    if [group.get("heading") for group in people.get("groups", [])] != expected_group_headings:
        errors.append("People subsection headings are missing or out of order")
    graduate_group = next(
        (group for group in people.get("groups", []) if group.get("id") == "graduate-student-researchers"),
        {},
    )
    expected_lior = {
        "name": "Lior Gabay",
        "role": "M.S. Candidate, Materials Science and Engineering, University of California, Los Angeles",
        "image": "assets/lior-gabay-cropped.jpg",
        "education": [
            "B.S., Materials Engineering, University of California, Los Angeles, 2026",
        ],
        "research_bio": "I am currently a master’s student at UCLA. My previous research interests include soft robotics, polymer systems, and polymer matrix composites (PMCs). I’m currently transitioning into semiconductors and electronic materials.",
        "bio": "Outside the lab, I enjoy gaming, trying new foods, and going out with friends.",
    }
    expected_julian = {
        "name": "Julian Liu",
        "role": "M.S. Candidate, Bioengineering, University of California, Los Angeles",
        "image": "assets/julian-liu.jpg",
        "education": [
            "B.S., Physics, Massachusetts Institute of Technology, 2023",
        ],
        "research_bio": "I am currently a master’s student at UCLA interested in applying atomic layer deposition (ALD) to novel catalysts and devices. My prior background spans industry work in silicon photonics and computational chemistry research on transition metal complexes.",
        "bio": "My favorite food is lasagna, which is also deposited layer by layer.",
    }
    expected_vedant = {
        "name": "Vedant Bhargava",
        "role": "M.S. Candidate, Materials Science and Engineering, University of California, Los Angeles",
        "image": "assets/vedant-bhargava.jpg",
        "education": [
            "B.S., Materials Science and Engineering, National Institute of Technology Karnataka",
        ],
        "research_bio": "I am a current master’s student at UCLA and completed my bachelor’s degree at the National Institute of Technology Karnataka. My research interests include exploring high-k dielectric materials for memory-storage applications, as well as technologies related to semiconductor manufacturing and optimization.",
        "bio": "Beyond the lab, I enjoy watching Formula One, playing squash, driving go-karts, and exploring new cuisines.",
    }
    expected_nicky = {
        "name": "Yi-Chun “Nicky” Chou",
        "role": "M.S. Candidate, Materials Science and Engineering, University of California, Los Angeles",
        "image": "assets/nicky-chou.jpg",
        "education": [
            "B.S., Materials Science and Engineering, National Cheng Kung University, Tainan, Taiwan",
        ],
        "research_bio": "I am currently a master’s student at UCLA. My previous research focused on sol-gel-derived aluminum oxide thin films for resistive random-access memory (RRAM) devices. My current research interests include high-κ gate dielectrics with potential applications in oxide transistors.",
        "bio": "Outside the lab, I enjoy gaming and watching TV shows.",
    }
    if graduate_group.get("people") != [expected_lior, expected_julian, expected_vedant, expected_nicky]:
        errors.append(
            "Graduate Student Researchers must contain complete profiles for Lior Gabay, Julian Liu, Vedant Bhargava, and Yi-Chun “Nicky” Chou"
        )
    undergraduate_group = next(
        (group for group in people.get("groups", []) if group.get("id") == "undergraduate-researchers"),
        {},
    )
    expected_leon = {
        "name": "Leon Lee",
        "role": "B.S. Materials Science and Engineering",
        "image": "assets/leon-lee.jpg",
        "bio": "I still have 3 baby teeth.",
    }
    if undergraduate_group.get("people") != [expected_leon]:
        errors.append("Undergraduate Researchers must contain Leon Lee’s complete profile")
    expected_alumni = [{"name": "None", "degree": "—", "year": "—", "placement": "—"}]
    if people.get("alumni") != expected_alumni:
        errors.append("Alumni placeholder row must read None | — | — | —")
    people_records = [principal_investigator]
    people_records.extend(person for group in people.get("groups", []) for person in group.get("people", []))
    for person in people_records:
        image = person.get("image")
        if image and not (ROOT / image).exists():
            errors.append(f"Missing image for {person.get('name', 'person')}: {image}")

    people_renderer = (ROOT / "assets" / "site.js").read_text(encoding="utf-8")
    required_renderer_calls = [
        "educationList(pi.training)",
        'appendProfileMeta("Email", pi.email',
        'appendProfileMeta("Office", pi.office)',
        "appendMailingAddress(pi.mailing_address)",
        'document.createElement("address")',
        "pi.links.forEach",
        "person.bio",
        'biography.className = "person-bio"',
    ]
    for call in required_renderer_calls:
        if call not in people_renderer:
            errors.append(f"People renderer does not visibly render required PI content: {call}")

    research_document = (ROOT / "research.html").read_text(encoding="utf-8")
    if research_document.count('class="research-thrust"') != 3:
        errors.append("Research page must contain exactly three top-level thrusts")
    if research_document.count('class="research-thrust-button"') != 3:
        errors.append("Each Research thrust must have exactly one summary toggle")
    if research_document.count('type="button"') != 3:
        errors.append("Research summary toggles must use native buttons")
    if research_document.count('aria-controls="research-detail-') != 3:
        errors.append("Each Research summary toggle must identify its detail panel")
    if research_document.count('class="research-expanded-media"') != 3:
        errors.append("Each Research detail panel must contain one media region")
    required_research_images = {
        'src="assets/research/thrust-2-zro2-film.png?v=20261108-1"': "Atomic-resolution electron microscopy of an ultrathin ZrO2 film showing ferroelectric, antiferroelectric, and dielectric phases.",
        'src="assets/research/thrust-3-transistor.png"': "Electron microscopy image of a nanoscale silicon transistor.",
    }
    for source, alt in required_research_images.items():
        if source not in research_document or f'alt="{alt}"' not in research_document:
            errors.append(f"Research page is missing a supplied figure or its required alt text: {source}")
    if 'aria-label="Schematic of atomic layer deposition and conformal thin-film growth."' not in research_document:
        errors.append("Research page is missing the required accessible description for the pending ALD figure")
    if research_document.count('class="research-subtopics"') != 3:
        errors.append("Each Research detail panel must contain a subtopic group")
    if research_document.count("<p>TBD</p>") != 9:
        errors.append("Each Research subtopic must use the exact TBD body text")
    required_research_headings = {
        "Atomically Precise Synthesis",
        "Materials at Ultrathin &amp; Ultrasmall Limits",
        "Functional Materials for Energy-Efficient Electronics",
        "Atomic Layer Deposition",
        "Heterostructures &amp; Interfaces",
        "Conformal Growth in 3D Architectures",
        "Dimensional Scaling &amp; Phase Stability",
        "Interfaces, Grain Size &amp; Confinement",
        "Emergent Properties at the Unit-Cell Limit",
        "Energy-Efficient Logic &amp; Memory",
        "Multifunctional Electronics",
        "Beyond-CMOS &amp; Quantum Integration",
    }
    if any(heading not in research_document for heading in required_research_headings):
        errors.append("Research page is missing one or more required thrust or subtopic headings")
    if any(old_class in research_document for old_class in ("research-grid", "research-direction", "direction-number")):
        errors.append("Research page still contains the obsolete four-card layout")
    required_research_behavior = [
        'aria-expanded="false"',
        "data-research-target",
        'toggle.setAttribute("aria-expanded", "true")',
        "closeAll();",
    ]
    if any(token not in research_document + people_renderer for token in required_research_behavior):
        errors.append("Research page is missing accessible single-expansion behavior")

    join_document = (ROOT / "join.html").read_text(encoding="utf-8")
    required_join_content = {
        "We do not currently have funded postdoctoral positions available.",
        "Current or admitted UCLA graduate students",
        "Undergraduate students",
        "Prospective Ph.D. students",
        "https://ugresearch.ucla.edu/",
        "https://www.seasoasa.ucla.edu/urp/",
        "https://www.mse.ucla.edu/graduate-admissions/",
    }
    if any(item not in join_document for item in required_join_content):
        errors.append("Join Us page is missing required application guidance or official UCLA links")
    if any(old_heading in join_document for old_heading in ("Who we are recruiting", "Research areas", "Get in touch")):
        errors.append("Join Us page still contains an obsolete large section")

    index_document = (ROOT / "index.html").read_text(encoding="utf-8")
    if 'src="assets/lattice.svg?v=20261108-3" alt=""' not in index_document:
        errors.append("Decorative homepage artwork must use empty alt text")
    required_home_tiles = {
        '<a class="home-link" href="research.html">': ("01", "Research", "Atomic-scale synthesis, ultrathin materials, and functional electronic systems."),
        '<a class="home-link" href="people.html">': ("02", "Meet the Team", "Meet the researchers building the Atoms to Bits Lab at UCLA."),
        '<a class="home-link" href="join.html">': ("03", "Join the Lab", "Opportunities for graduate students, undergraduate researchers, and postdoctoral researchers."),
    }
    for link, content in required_home_tiles.items():
        if link not in index_document or any(item not in index_document for item in content):
            errors.append(f"Homepage is missing a required summary tile: {content[1]}")

    publications = json.loads((ROOT / "data" / "publications.json").read_text(encoding="utf-8"))
    if not publications:
        errors.append("Publication data is empty")
    years = []
    for item in publications:
        try:
            years.append(int(item.get("year") or 0))
        except (TypeError, ValueError):
            years.append(0)
    if years != sorted(years, reverse=True):
        errors.append("Publications are not sorted newest-first")
    if len({item.get("id") for item in publications}) != len(publications):
        errors.append("Publication IDs are not unique")
    required = {"id", "title", "authors", "venue", "year", "url", "hidden"}
    for index, item in enumerate(publications):
        if not required.issubset(item):
            errors.append(f"Publication {index} is missing required fields")
        try:
            year = int(item.get("year") or 0)
        except (TypeError, ValueError):
            year = 0
        if item.get("hidden") is not True and year <= 0:
            errors.append(f"Visible publication has an invalid year: {item.get('title', index)}")
        if item.get("hidden") is True and not item.get("hidden_reason"):
            errors.append(f"Hidden publication is missing hidden_reason: {item.get('title', index)}")

    expected_hidden = {
        "Structure-Property Relations in the Polar Vortex System": "thesis",
        "Coherent Electric Field Manipulation of Single-Spins in Er 3-Doped PbTiO 3 Thin Films": "missing year",
        "Supporting Information for Interlayer coupling controlled ordering and phases in polar vortex superlattices": "supporting information",
        "Unleashing the Electromechanical Response of Ferroelastic Domain Reorganization in Mixed‐Phase Tetragonal Ferroelectric Multilayers (Adv. Mater. 19/2026)": "duplicate/cover entry",
    }
    by_title = {item.get("title"): item for item in publications}
    for title, reason in expected_hidden.items():
        item = by_title.get(title)
        if not item or item.get("hidden") is not True or item.get("hidden_reason") != reason:
            errors.append(f"Required editorial exclusion is missing or incorrect: {title}")
    for item in publications:
        if "APS March Meeting Abstracts" in str(item.get("venue", "")):
            if item.get("hidden") is not True or item.get("hidden_reason") != "conference abstract":
                errors.append(f"APS meeting abstract is not hidden correctly: {item.get('title')}")

    script = (ROOT / "assets" / "site.js").read_text(encoding="utf-8")
    if "item.hidden !== true" not in script:
        errors.append("Publication renderer does not omit hidden records")
    if 'String(publication.year || "Other")' in script or '"Other"' in script:
        errors.append("Publication renderer still creates an Other year group")
    if 'document.createElement("details")' not in script or 'document.createElement("summary")' not in script:
        errors.append("Publication renderer is missing native details/summary accordions")
    if "new Date().getFullYear()" not in script or "section.open = year === defaultOpenYear" not in script:
        errors.append("Publication renderer is missing future-proof default-open behavior")
    static_years = StaticYearParser()
    static_years.feed((ROOT / "publications.html").read_text(encoding="utf-8"))
    if static_years.empty_groups:
        errors.append("Publications HTML contains an empty static year section")

    lattice = ElementTree.parse(ROOT / "assets" / "lattice.svg").getroot()
    lattice_ids = {node.get("id") for node in lattice.iter() if node.get("id")}
    required_lattice_ids = {
        "free-atoms",
        "transition-atoms",
        "lattice",
        "device-transition",
        "transistor",
        "source-drain-routing",
        "gate-routing",
    }
    if not required_lattice_ids.issubset(lattice_ids):
        errors.append("Lattice artwork is missing one or more required semantic groups")
    deprecated_lattice_ids = {
        "device-tiers",
        "signal-lines",
        "device-layers",
        "interconnects",
        "device-interposer",
        "active-devices",
        "upper-device-tiers",
        "vertical-vias",
        "signal-routing",
        "io-nodes",
    }
    if lattice_ids.intersection(deprecated_lattice_ids):
        errors.append("Lattice artwork still contains a deprecated slab-stack group")
    if any(node.tag.rsplit("}", 1)[-1] == "text" for node in lattice.iter()):
        errors.append("Lattice artwork must not contain visible text")
    animated_svg_elements = {"animate", "animateMotion", "animateTransform", "set"}
    if any(node.tag.rsplit("}", 1)[-1] in animated_svg_elements for node in lattice.iter()):
        errors.append("Lattice artwork must remain static")

    site_sources = [ROOT / name for name in PAGES]
    site_sources.extend(path for path in (ROOT / "assets").rglob("*") if path.is_file())
    site_text = "\n".join(path.read_text(encoding="utf-8", errors="ignore") for path in site_sources)
    if "growthCanvas" in site_text or "<canvas" in site_text:
        errors.append("Old atom animation code is still present")
    if "gradient" in site_text.casefold():
        errors.append("A gradient remains even though the design disallows gradients")
    placeholder_labels = ("Figure forthcoming", "Headshot forthcoming", "portrait-placeholder")
    if any(label in site_text for label in placeholder_labels):
        errors.append("A public-facing placeholder remains in the site")

    if errors:
        print("Validation failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(f"Validated {len(PAGES)} pages, {len(publications)} publications, local assets, data, and CNAME.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
