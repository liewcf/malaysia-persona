# Dataset reference

[NVIDIA Nemotron-Personas-Malaysia](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia), [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). See the [pinned dataset card and author citation](https://huggingface.co/datasets/nvidia/Nemotron-Personas-Malaysia/blob/79a50e90c576493ad8fd406636a85b6696ef1979/README.md). The [acquisition command](../README.md#quick-start) creates a local `manifest.json` with the installed revision and checksums.

## Observed release

The three official train Parquet shards each contain 50,000 rows with identical column names and types. Combined length is 299,273,470 bytes. All SHA-256 values matched Hugging Face metadata. The measured record count, narrative count, age range, 25 columns and geographic counts agree with the published schema.

| Field or group | Observations |
| --- | --- |
| `uuid` | 150,000 unique 32-character lowercase hexadecimal strings. Use alongside the revision |
| `age` | BIGINT, all integer ages 20–95. All other columns are VARCHAR |
| `sex` | Lelaki 75,875 and Perempuan 74,125. No independent gender identity field |
| `marital_status` | Berkahwin 104,660, Belum pernah berkahwin 36,499, Balu/Duda 7,732, Bercerai 1,109 |
| `labour_status` | Bekerja 96,507, Penganggur 3,017, Luar Tenaga Buruh 50,476 |
| `occupation` | Ten broad employed groups and one combined non-employed category. This label alone cannot distinguish retirees, students or homemakers |
| `education_level` | Eight categories spanning no formal education, primary, two secondary levels, pre-university, technical and two tertiary groups. List them with `personas filters --field education_level` |
| `region`, `state`, `district`, `city` | 6 regions, 13 states and 3 federal territories, 144 district labels and 1,556 city labels |
| `postcode`, `country` | 1,948 five-digit values, 11,922 rows with leading zeros. Country is Malaysia throughout |
| Six descriptive fields | `persona`, `professional_persona`, `sports_persona`, `arts_persona`, `travel_persona`, `culinary_persona` |
| Six additional attributes | `cultural_background`, `skills_and_expertise`, `skills_and_expertise_list`, `hobbies_and_interests`, `hobbies_and_interests_list`, `career_goals_and_ambitions`. List-like columns are strings, never evaluated |

The card labels narratives as Malay and visible samples agree. No automated language classification was performed. Text language cannot establish individual language proficiency. The card describes 149,998 unique full-name combinations but provides no dedicated name column. Names can repeat. No attempt was made to infer identity. UUIDs, not names or narrative counts, identify records.

The full audit found zero null or trimmed-empty cells, zero duplicate UUIDs, zero duplicate complete rows and zero repeated content fingerprints when excluding UUID. The latter uses SHA-256 over the ordered JSON representation of all 24 remaining fields. It detects exact repeats, not paraphrases or contradictions. The card's marital-status discussion mentions separation but the structured data has four categories. No separate separation filter is inferred.

## Selection rules

- The ten read-only tools use exact categorical matches after case folding and explicit alias lookup. Repeat a field to accept several values. Unsupported labels fail. Age bounds are inclusive. Literal keywords search the source text, including the two stringified list fields.
- `random` ranks UUIDs by SHA-256 over UTF-8 decimal seed, a colon and the UUID. UUID resolves ties. A fresh 53-bit seed is returned when omitted. Replay requires the same dataset, canonical filters, method, method version, count and seed. This is deterministic pseudo-random ranking.
- `stratified` takes one record per observed primary group per round, with group order determined by the seeded group digest. A partial round takes the earliest available groups. Exhausted groups drop out. The allocation is equal where possible and intentionally unweighted.
- `diverse` adds a first pass across distinct secondary values within each primary group before reuse. Groups default to state and district. Returned quotas show actual group counts. A shortfall is reported if the entire eligible pool is too small. Coverage is purposive. Neither balanced method estimates prevalence.
- `age_band` is derived in ten-year bins. Coverage ends at 95 even in the 90–99 bin. For summaries, percentages use the full filtered denominator with missingness shown separately. Empty groups return null percentages, zero counts and the release's category labels.
- Fixed panels preserve ordered UUIDs. Named recipes use seed 42. The Klang Valley proxy covers WP Kuala Lumpur, Petaling, Klang, Gombak and Ulu Langat district labels. It is an approximation. East Malaysia includes Sabah, Sarawak and WP Labuan. The region Wilayah Sabah includes WP Labuan. For Sabah alone use the state. Young workers are aged 20–34, middle-aged workers 35–54 and seniors 60+. These are project definitions.

Do not infer income, parenthood, religion, ethnicity, language fluency, job, intent or purchasing behaviour from unrelated proxies. Structured counts describe this synthetic release. Simulation cannot measure demand or replace field research. Original files remain unchanged. Excerpts, translations and simulation should always be labelled.
