# FrontDraft

FrontDraft turns a design reference into an editable landing page and hands over a ZIP of source files. The bundled Fern & Field sample runs locally without API credentials.

## Start locally

Install Docker with Compose v2, Python 3.11 or later, and Node.js 22.12 or later. From the repository root:

```sh
cp .env.example .env
docker compose up -d --wait
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/alembic upgrade head
npm --prefix editor ci
```

Start the API and editor in two terminals from the repository root:

```sh
.venv/bin/uvicorn backend.frontdraft.app:app --host 127.0.0.1 --port 8000 --reload --reload-dir backend
```

```sh
npm --prefix editor run dev
```

Open [FrontDraft](http://127.0.0.1:5173), choose **Open the sample**, and select **Hero**. Change its heading, layout, or mobile order. The preview updates as you edit. **Save edits** creates a revision. **Undo** moves back one saved revision. Use **Desktop** and **Mobile** to check responsive behavior, then choose **Export ZIP**. Extract the ZIP and open `index.html` directly. The stylesheet and images load from the extracted folder.

## Server environment

| Variable | Purpose |
| --- | --- |
| `DATABASE_URL` | PostgreSQL connection string. The example points to Compose on `127.0.0.1:54329`. FastAPI and Alembic use the same setting. For Supabase Postgres later, set it to your backend connection string with SSL enabled and run the same migrations. |
| `FRONTDRAFT_STORAGE` | Local asset directory, defaulting to `.frontdraft`. Relative paths resolve from the repository root. Preserve this folder along with the database when backing up projects. |
| `FRONTDRAFT_AI_PROVIDER` | Defaults to `gemini`. Set to `openai` to use OpenAI. |
| `GEMINI_API_KEY` | Required for AI features when using Gemini. |
| `GEMINI_MODEL` | A Gemini model that supports image inputs and structured output. Defaults to `gemini-3.8-flash`. |
| `OPENAI_API_KEY` | Required for AI features when using OpenAI. |
| `OPENAI_MODEL` | A vision-capable model that supports Structured Outputs. Defaults to `gpt-4.1-mini`. |
| `FIGMA_TOKEN` | A personal access token with `file_content:read` scope and access to the file being imported. |

To enable Gemini, create a [Google AI Studio API key](https://aistudio.google.com/app/apikey), set `GEMINI_API_KEY` in the server's `.env`, and restart the API. The [Gemini structured output API](https://ai.google.dev/gemini-api/docs/structured-output) returns JSON that FrontDraft validates before saving.

## Import design references

- **Screenshot.** Choose a PNG, JPEG, or WebP up to 8 MB and 20 million pixels. FrontDraft keeps the reference on disk and sends it to the configured vision model for component mapping. A hero with no separate image uses a placeholder. Upload its final image through **Upload hero image**.
- **Prompt edit.** Save or discard manual edits, select a section, and submit a focused request such as “Put the booking button above the photo on mobile.” A successful edit creates a revision. Requests outside the selected component's fields return an explanation without changing the project.
- **Figma.** Create a personal access token in Figma account settings with `file_content:read`. Select a landing page frame in Figma Design and copy the link to selection. Paste the URL with its `node-id` into **Import Figma**. FrontDraft requests the node and rendered image using the [Figma file endpoints](https://developers.figma.com/docs/rest-api/file-endpoints/). Public multi-user import requires Figma OAuth. [Figma authentication documentation](https://developers.figma.com/docs/rest-api/authentication/)

For direct Figma mapping, use named section frames such as **Navbar**, **Hero**, **Features**, **CTA**, and **Footer** with horizontal or vertical auto layout. Use text layers named **Brand**, **Heading**, **Body**, **Eyebrow**, or **Note** as appropriate. Put a linked label inside a **Button** layer and navigation links inside **Links**. Put feature cards inside **Items**, each with **Title** and **Body** layers. FrontDraft maps supported solid fills and hero vertical padding to theme tokens. Ambiguous layouts use the rendered frame and relevant layer data for vision mapping. If Figma access or rendering fails, export the frame yourself and use screenshot import.

## PageSpec and revisions

PageSpec v1 is a typed JSON document with page metadata, theme tokens, and ordered navbar, hero, feature grid, CTA, and footer sections. Each section has a stable ID and a small set of layout variants. A split hero has an explicit mobile content order. Pydantic validates the page and section edits before rendering or saving.

One Jinja2 renderer serves the preview and the export. The preview runs in an opaque sandboxed iframe with scripts disabled. Templates escape text, links are restricted to HTTP(S), mailto, and page anchors, and images must refer to an asset owned by the project. The ZIP contains `index.html`, `styles.css`, and the referenced local assets. The built-in components require no JavaScript or external runtime.

PostgreSQL stores project metadata, asset metadata with relative paths, and immutable JSONB revisions. Saving inserts a revision and updates the project's active pointer in one transaction. Undo follows the active revision's parent. Saving after undo creates a new branch with the next revision number.

To verify restart persistence, save two edits in a sample project and note its revision. Restart the services:

```sh
docker compose restart postgres
docker compose up -d --wait
.venv/bin/alembic check
```

Stop and restart the API using its startup command. Reload the editor, reopen the project, and confirm the same active revision and preview. Undo twice and reload again to confirm the earlier revision remains active. The Compose volume `frontdraft-data` retains PostgreSQL data across container replacement. `docker compose down` preserves it. The `-v` flag deletes it.

## Checks

```sh
.venv/bin/python -m pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q backend/tests
npm --prefix editor run build
```

With the local stack running, run the Chromium workflow:

```sh
.venv/bin/python -m playwright install chromium
FRONTDRAFT_BROWSER_URL=http://127.0.0.1:5173 .venv/bin/python -m pytest -q backend/tests/test_browser.py
```

The suite checks spec validation, section-local edits, ZIP contents, mocked Gemini, OpenAI, and Figma responses, and the sample browser flow. To test live integrations, configure the optional credentials and import a screenshot, submit a hero prompt, and import a Figma frame you can access.
