# Project 2 (Gmail): LinkedIn profile to cover letter by Gmail, in Cursor

No code and no Gemini key. Cursor's own AI does the thinking, and Composio's
MCP server gives it the LinkedIn and Gmail tools.

## What you need
- Cursor, signed in (the free plan is enough if Agent mode works for you).
- Your Composio account with **Gmail** and **LinkedIn** connected
  (Composio dashboard > connect each app with your own account).

## 1. Add the MCP server in Cursor
Cursor > Settings > MCP (Tools & Integrations) > Add new MCP server, or put the
contents of `mcp.json` (in this folder) into `~/.cursor/mcp.json`.

`mcp.json` holds only the URL. When Cursor connects, it opens a Composio sign-in
in your browser (OAuth), so no key is stored in the file. If your Cursor asks for
a key instead, add `"headers": {"x-consumer-api-key": "<your key>"}` in your own
copy only, and never commit it.

Check that the server shows a green dot and lists COMPOSIO_* tools.

## 2. Prompt 1 (screenshot 1)
Open a new Agent chat (Ctrl/Cmd + I), choose Agent mode, and send:

> Use the Composio MCP tools to fetch my LinkedIn profile details
> (name, headline and any other fields available) and show them to me.

Approve the tool calls when Cursor asks. When the answer is on screen, take a
screenshot that shows the prompt, the MCP tool calls and the answer.

## 3. Prompt 2 (screenshot 2)
In the same chat, send:

> Using that LinkedIn profile, write a short professional cover letter for a
> Software Engineer role. Then use the Gmail tool to send it to my own email
> address with the subject "AI Generated Cover Letter".

Cursor will show the Gmail send call before it runs. Check that the "to" address
is your own, then approve it. Screenshot the prompt, the tool calls and the
answer.

## 4. Submit
Upload both screenshots to Cloudinary (Assets > Upload > right-click > Copy URL >
Original). In the submission form choose **Gmail** as the project and paste the
two links into Prompt 1 and Prompt 2.
