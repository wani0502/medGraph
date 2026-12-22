import xml.etree.ElementTree as ET
from backend.ingestion.text_cleaner import clean_text


def _element_text(element: ET.Element | None) -> str:
    if element is None:
        return ""
    return clean_text("".join(element.itertext()))


def _parse_pub_date(article_elem: ET.Element) -> str:
    pub_date = article_elem.find(".//Journal/JournalIssue/PubDate")
    if pub_date is None:
        return ""
    year = _element_text(pub_date.find("Year"))
    month = _element_text(pub_date.find("Month"))
    day = _element_text(pub_date.find("Day"))
    if year:
        parts = [p for p in (year, month, day) if p]
        return " ".join(parts)
    return _element_text(pub_date.find("MedlineDate"))


def _parse_abstract(article_elem: ET.Element) -> str:
    sections = article_elem.findall(".//Abstract/AbstractText")
    if not sections:
        return ""
    parts = []
    for sec in sections:
        text = _element_text(sec)
        if not text:
            continue
        label = sec.attrib.get("Label")
        if label:
            parts.append(f"{label.strip()}: {text}")
        else:
            parts.append(text)
    return " ".join(parts)


def _parse_authors(article_elem: ET.Element) -> list[str]:
    authors = []
    for author in article_elem.findall(".//AuthorList/Author"):
        fore = _element_text(author.find("ForeName"))
        last = _element_text(author.find("LastName"))
        full_name = f"{fore} {last}".strip()
        if full_name:
            authors.append(full_name)
        else:
            collective = _element_text(author.find("CollectiveName"))
            if collective:
                authors.append(collective)
    return authors


def parse_pubmed_xml(xml_content: str) -> list[dict]:
    root = ET.fromstring(xml_content)
    papers = []

    for record in root.findall(".//PubmedArticle"):
        pmid = _element_text(record.find(".//MedlineCitation/PMID"))
        article = record.find(".//MedlineCitation/Article")
        if not pmid or article is None:
            continue

        title = _element_text(article.find("ArticleTitle"))
        abstract = _parse_abstract(article)
        if not abstract:
            continue

        doi = _element_text(record.find(".//PubmedData/ArticleIdList/ArticleId[@IdType='doi']"))
        pmcid = _element_text(record.find(".//PubmedData/ArticleIdList/ArticleId[@IdType='pmc']"))
        journal = _element_text(article.find(".//Journal/Title"))
        pub_types = [
            _element_text(pt)
            for pt in article.findall(".//PublicationTypeList/PublicationType")
            if _element_text(pt)
        ]

        papers.append({
            "pmid": pmid,
            "pmcid": pmcid,
            "doi": doi,
            "title": title,
            "abstract": abstract,
            "authors": _parse_authors(article),
            "publication_date": _parse_pub_date(article),
            "journal": journal,
            "publication_types": pub_types,
            "source_url": f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        })

    return papers