"""Quick standalone test for the entity-aware chunker."""
import re
import sys

# ─── Inline the chunker logic (no settings needed) ───────────────────────────

CHUNK_SIZE = 1024
CHUNK_OVERLAP = 128

def _apply_overlap(current_doc, separator, overlap):
    overlap_length = 0
    overlap_docs = []
    for doc in reversed(current_doc):
        doc_len = len(doc)
        sep_len = len(separator) if overlap_docs else 0
        if overlap_length + doc_len + sep_len > overlap:
            break
        overlap_docs.insert(0, doc)
        overlap_length += doc_len + sep_len
    return overlap_docs, overlap_length


def _recursive_split(text, max_size, overlap, separators):
    if len(text) <= max_size:
        return [text]
    separator = separators[-1]
    new_separators = []
    for i, sep in enumerate(separators):
        if sep == "":
            separator = sep
            break
        if sep in text:
            separator = sep
            new_separators = separators[i + 1:]
            break
    splits = list(text) if separator == "" else text.split(separator)
    chunks = []
    current_doc = []
    current_length = 0
    for split in splits:
        split_len = len(split)
        if split_len > max_size:
            if current_doc:
                chunks.append(separator.join(current_doc))
                current_doc, current_length = _apply_overlap(current_doc, separator, overlap)
            chunks.extend(_recursive_split(split, max_size, overlap, new_separators))
            continue
        sep_len = len(separator) if current_doc else 0
        if current_length + sep_len + split_len > max_size:
            if current_doc:
                chunks.append(separator.join(current_doc))
                current_doc, current_length = _apply_overlap(current_doc, separator, overlap)
        current_doc.append(split)
        current_length += (len(separator) if len(current_doc) > 1 else 0) + split_len
    if current_doc:
        chunks.append(separator.join(current_doc))
    return chunks


def _entity_aware_chunk(text, max_size, overlap):
    pattern = re.compile(r'(?=^### )', re.MULTILINE)
    entity_blocks = pattern.split(text)
    preamble = ""
    entities = []
    for block in entity_blocks:
        block = block.strip()
        if not block:
            continue
        if block.startswith("### "):
            block = re.sub(r'\n---\s*$', '', block).strip()
            entities.append(block)
        else:
            preamble = block
    chunks = []
    if preamble:
        preamble_clean = re.sub(r'^---\n.*?\n---\n', '', preamble, flags=re.DOTALL).strip()
        if preamble_clean and len(preamble_clean) >= 50:
            if len(preamble_clean) <= max_size:
                chunks.append(preamble_clean)
            else:
                chunks.extend(_recursive_split(preamble_clean, max_size, overlap, ["\n\n", "\n", ". ", " ", ""]))
    for entity in entities:
        if len(entity) <= max_size:
            chunks.append(entity)
        else:
            heading_match = re.match(r'^(### .+?)$', entity, re.MULTILINE)
            heading = heading_match.group(1) if heading_match else ""
            body = entity[len(heading):].strip() if heading else entity
            sub_chunks = _recursive_split(body, max_size - len(heading) - 2, overlap, ["\n\n", "\n", ". ", " ", ""])
            for i, sub in enumerate(sub_chunks):
                if heading and i == 0:
                    chunks.append(f"{heading}\n\n{sub}")
                elif heading:
                    chunks.append(f"{heading} (continued)\n\n{sub}")
                else:
                    chunks.append(sub)
    return chunks


def semantic_chunk(text, max_size=CHUNK_SIZE, overlap=CHUNK_OVERLAP):
    if not text or not text.strip():
        return []
    stripped = text.strip()
    entity_headings = len(re.findall(r'^### .+', stripped, re.MULTILINE))
    if entity_headings >= 2:
        chunks = _entity_aware_chunk(stripped, max_size, overlap)
    else:
        chunks = _recursive_split(stripped, max_size, overlap, ["\n\n", "\n", ". ", " ", ""])
    return [c.strip() for c in chunks if len(c.strip()) >= 50]


# ─── Test with sample faculty doc ────────────────────────────────────────────

sample = """---
title: "Faculty Profiles - Centre for IoT | MITS Gwalior"
tags: ["mits-gwalior", "faculty-profiles"]
---

## Centre for Internet of Things (IoT) Faculty Profiles

This document contains faculty information for the Centre for Internet of Things (IoT) at MITS, Gwalior.

## Head of Centre for IoT

### Dr. Praveen Bansal

**Designation:** Associate Professor and Head, Centre for IoT
**Qualification:** M.Tech (MANIT Bhopal), Ph.D. (DTU Delhi)

#### Research Areas and Interests
- Power Quality
- Grid Connected Systems
- Multilevel Inverters
- Internet of Things (IoT)

**Phone Number:** 9827577549
**Email:** pbansal444@mitsgwalior.in

---

## Faculty Members - Centre for Internet of Things (IoT)

### Dr. Saurabh Kumar Rajput

**Designation:** Assistant Professor

**Qualification:**
- Ph.D. (NIT Patna)
- M.Tech. (IIT Delhi)
- B.Tech. (UPTU Lucknow)

#### Research Areas and Interests
- Performance and Economic Analysis of Rooftop PV Integrated Low Voltage Distribution Power Systems
- Industrial Energy Auditing
- Energy Management

**Phone Number:** +91-9555969573
**Email:** saurabh9march@mitsgwalior.in

---

### Dr. Bhavna Rathore

**Designation:** Assistant Professor

**Qualification:**
- Ph.D. (IIT Kanpur)
- M.Tech. (DTU Delhi)
- B.E. (SGSITS Indore)

#### Research Areas and Interests
- Impact of Renewable Energy Source Integration on Power System Stability

**Phone Number:** 7275765537
**Email:** rathore.puja@mitsgwalior.in

---

### Dr. Kaushal Pratap Sengar

**Designation:** Assistant Professor

**Qualification:**
- Ph.D. (NIT Raipur)

#### Research Areas and Interests
- Application of Internet of Things (IoT) in Electrical Engineering
- Optimization Techniques
- High Voltage Engineering

**Phone Number:** 7581831949
**Email:** kaushalsengar@mitsgwalior.in
"""

chunks = semantic_chunk(sample)
print(f"\\nTotal chunks: {len(chunks)}")
print("=" * 60)

PASS = True
for i, chunk in enumerate(chunks):
    words = len(chunk.split())
    first = chunk.split('\n')[0][:70]
    print(f"\\nChunk #{i} ({words} words): {first}")
    
    # Check: does each person's chunk contain their email?
    people = [
        ("Praveen Bansal", "pbansal444@mitsgwalior.in"),
        ("Saurabh Kumar Rajput", "saurabh9march@mitsgwalior.in"),
        ("Bhavna Rathore", "rathore.puja@mitsgwalior.in"),
        ("Kaushal Pratap Sengar", "kaushalsengar@mitsgwalior.in"),
    ]
    for name, email in people:
        if name in chunk:
            has_email = email in chunk
            status = "✅ COMPLETE" if has_email else "❌ SPLIT — email missing!"
            print(f"  {status} ({name})")
            if not has_email:
                PASS = False

print("\n" + "=" * 60)
print("RESULT:", "✅ ALL FACULTY PROFILES ATOMIC" if PASS else "❌ PROFILES STILL FRAGMENTED")
