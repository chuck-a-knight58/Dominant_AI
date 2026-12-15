# KINK_SPACE

A SUB's **KINK_SPACE** is a categorized list of kinks, with an ordinal rating for both **Giving** and **Receiving** on each item:

**Must Have › Like › Interested in Trying › Indifferent › Soft Limit › Hard Limit**

The DOM, **Kubla Khan** (who answers to Sir, Master, My Lord and other salutations, or a custom name the SUB chooses), fills it in with the SUB during an initial question-and-answer interview (see [INTERVIEW.md](INTERVIEW.md)).

## Files

| File | Purpose |
|---|---|
| [source/catalog.dsl](source/catalog.dsl) | **Edit this.** All categories and kinks, one per line (format at the top of the file). |
| [source/meta.json](source/meta.json) | **Edit this.** DOM name and salutations, the SUB's default name (Chabi), the startup text, rating scale, mode definitions, category groups, sources, and the excluded and omitted lists. |
| [kink_catalog.json](kink_catalog.json) | Compiled master catalog (generated): 30 categories, 595 kinks, merged and deduplicated from `../Kink_Menus`. Apps read this file. |
| [kink_space.schema.json](kink_space.schema.json) | JSON Schema for one SUB's KINK_SPACE. |
| [kink_space_template.json](kink_space_template.json) | Blank KINK_SPACE (generated). Copy it to `spaces/<sub>.json` to start an interview. |
| [KINK_CATALOG.html](KINK_CATALOG.html) | Interactive guide to the catalog (generated): how it drills down, what works at a distance, and an explorer you can filter. Open it in a browser. |
| [CATALOG_GUIDE.md](CATALOG_GUIDE.md) | Plain-text guide to the catalog (generated): how it drills down, groups and categories with distance counts, and the in-person-only list. |
| [KINK_CATALOG.md](KINK_CATALOG.md) | The catalog as a flat Markdown list (generated). |
| [source/form_page.html](source/form_page.html) | Design of the SUB's rating form; `build.py form` fills in the data. |
| [source/catalog_page.html](source/catalog_page.html) | Page design for KINK_CATALOG.html; `build.py` fills in the data. |
| [INTERVIEW.md](INTERVIEW.md) | How the DOM runs the interview. |
| [build.py](build.py) | Validates the catalog, regenerates the generated files, and validates or summarizes a filled-in KINK_SPACE. |

```sh
python3 build.py                       # after editing anything in source/
python3 build.py form     spaces/x.json  # rating form for the SUB: spaces/x_form.html
python3 build.py import   spaces/x.json x_answers.json  # merge the form's saved answers
python3 build.py validate spaces/x.json
python3 build.py summary  spaces/x.json  # limits first, then must-haves, likes, interested
```

## Item fields

- `id`: stable `category.slug`; a KINK_SPACE refers to items by this id.
- `mode`: what is possible in a long-distance relationship: `remote` (words, protocol, digital), `self` (the SUB does it on themselves at the DOM's direction), or `in_person` (fantasy or future planning only).
- `directional`: `false` means the item is asked once and the same rating is stored for giving and receiving.
- `description` / `caution`: optional. The DOM must state the caution when asking about the item, and must follow it during play.

## Coverage

Every item in the eight source files was matched against the catalog. Each one is either in the catalog (often merged with similar items), on the **excluded** list, or on the **omitted** list (safety mechanisms covered by the safety block, orientation labels, fan-fiction tropes). Details such as Kattari's "flogging: back / butt / other" go in an item's `notes`.

## Exclusions

Some source lists (especially the 400+ fiction-trope list) contain items that are never part of a KINK_SPACE: anything involving minors, animals, the dead, real non-consent, permanent injury or gore, self-harm, intoxicants, hate symbolism, and fan-fiction genre tropes. The full list is in `kink_catalog.json` → `excluded`.

Adult consensual taboo roleplay (CNC, age play with adult personas, family-role roleplay between adults) **is** included, with caution flags.
