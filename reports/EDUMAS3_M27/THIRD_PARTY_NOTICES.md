# Third-party material and licences

An inventory to support the owner's licence decision. **No project licence has been chosen, and this is not legal advice or IP clearance.**

## Textbooks (downloaded by script, not stored in the repository or release copy)
| Work | Licence as stated by the source | Obligations if text is redistributed or shown |
|---|---|---|
| Crowell, Robbin, Angenent, *Fundamentals of Calculus* (commit 304a4b72) | CC BY-SA (repository file gives no version; book page links 3.0 US, archive record 4.0) | attribution, share-alike |
| Crowell, *Light and Matter*, mechanics chapters | CC BY-SA 3.0 | attribution, share-alike |
| Hefferon, *Linear Algebra* (commit 18ef721b) | CC BY-SA 2.5 or GFDL | attribution, share-alike |

The app shows passages with the author and book title. **Excluded:** OpenStax (prefaces forbid ingestion into LLMs or generative AI offerings without written permission); MIT OpenCourseWare was not used.

## Evaluation datasets (never redistributed; read from local files)
SciBench, MathDial, MRBench, TutorMoments (involves minors: local processing only), SPHERE, EdNet (non-commercial licence). Exact versions and terms: `reports/EDUMAS3_M26F/DATASET_AND_BASELINE_REGISTRY.md`. The release copy contains identifiers and hashes only.

## Other content
- Course text and exercises in `data/edu_*.json`: written for this project.
- Misconception codes cite Hestenes, Wells and Swackhamer (1992), Table II, by code only; no inventory items are reproduced.

## Models (not included)
Served locally: `Qwen/Qwen3.8-27B-INT4` (RedHatAI quantisation) and `Qwen/Qwen3-VL-Embedding-2B`. Check their model-card licences before any deployment; they were not reviewed here.

## Python packages (from installed package metadata)
| Licence family | Packages |
|---|---|
| MIT | annotated-doc, annotated-types, anyio, attrs, charset-normalizer, fastapi, filelock, h11, h2, hpack, hyperframe, iniconfig, jsonschema, jsonschema-specifications, narwhals, pillow (MIT-CMU), platformdirs, pluggy, pydantic, pydantic_core, pytest, PyYAML, referencing, rpds-py, ruff, truststore, typing-inspection, urllib3 |
| BSD | altair, click, flexcache, flexparser, fsspec, httpcore, httpcore2, httpx, httpx2, idna, itsdangerous, Jinja2, MarkupSafe, mpmath, networkx, numpy (with 0BSD/MIT/Zlib/CC0 parts), pandas, Pint, portalocker, protobuf, Pygments, python-dateutil, starlette, sympy, uvicorn, websockets |
| Apache-2.0 | grpcio, hf-xet, huggingface_hub, opentelemetry-api, packaging (or BSD-2), pyarrow, pydeck, python-multipart, qdrant-client, requests, streamlit, tzdata, watchdog |
| **MPL-2.0** (file-level copyleft) | certifi; tqdm (MPL-2.0 and MIT) |
| **LGPL-3.0** | psycopg, psycopg-binary |
| PSF-2.0 | typing_extensions |

For the licence decision: the Python dependencies are permissive except psycopg (LGPL, used as a library) and certifi/tqdm (MPL, unmodified). The textbook share-alike terms apply to the textbook text, which this project does not redistribute.
