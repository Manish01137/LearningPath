# Submission steps (Learning Path Generator)

The form needs 3 Cloudinary image links. Each screenshot must come from your own real run.

## 1. Run the project on your laptop
```bash
cd mcp-assignment
python -m venv venv
venv\Scripts\activate            # Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
copy .env.example .env           # Mac/Linux: cp .env.example .env
```
Open `.env` and fill in GEMINI_API_KEY, YOUTUBE_MCP_URL, and GOOGLE_DRIVE_MCP_URL or NOTION_MCP_URL.
Never commit `.env` or share it.

## 2. Screenshot 1: Cursor IDE, project folder structure
Open the `mcp-assignment` folder in Cursor (File > Open Folder). Expand the file tree on the left
(app.py, utils.py, prompt.py, config.py, learning_tools_server.py, tests, README.md) and take a screenshot.

## 3. Screenshot 2: Streamlit UI, user input
```bash
streamlit run app.py
```
At http://localhost:8501 the sidebar fills itself from `.env` (keys show as dots).
Choose Google Drive or Notion, type a goal such as "I want to learn Python basics in 5 days",
and take a screenshot before you click the button.

## 4. Screenshot 3: Streamlit UI, generated result
Click **Generate Learning Path**. Wait until the status box says Done, open **MCP tool calls**,
and take a screenshot showing the learning path and the tool calls.

## 5. Upload to Cloudinary and fill the form
In Cloudinary: Assets > Upload each image > right-click > Copy URL > Original.
Paste the 3 links into the form fields in the same order and submit.
