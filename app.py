import streamlit as st
import ftplib
import io
import difflib
import os
from datetime import datetime
from openai import OpenAI
import requests

st.set_page_config(
    page_title="WilsDomain AI Website Builder",
    page_icon="🛠️",
    layout="wide"
)

def init_session():
    defaults = {
        "ftp_connected": False,
        "ftp_host": "",
        "ftp_user": "",
        "ftp_pass": "",
        "ftp_port": 21,
        "ftp_dir": "/public_html",
        "files_list": [],
        "selected_file": None,
        "original_content": "",
        "proposed_content": "",
        "chat_history": [],
        "project_active": False,
        "project_stopped": False,
        "project_approved": False,
        "step_count": 0,
        "backup_log": []
    }
    for k, v in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = v

init_session()

def get_ftp_connection():
    ftp = ftplib.FTP()
    ftp.connect(st.session_state.ftp_host, int(st.session_state.ftp_port), timeout=15)
    ftp.login(st.session_state.ftp_user, st.session_state.ftp_pass)
    if st.session_state.ftp_dir:
        ftp.cwd(st.session_state.ftp_dir)
    return ftp

def list_remote_files():
    ftp = get_ftp_connection()
    files = []
    try:
        items = ftp.nlst()
        for item in items:
            if item not in [".", ".."]:
                files.append(item)
    finally:
        ftp.quit()
    return sorted(files)

def download_file_content(filename):
    ftp = get_ftp_connection()
    bio = io.BytesIO()
    try:
        ftp.retrbinary(f"RETR {filename}", bio.write)
    finally:
        ftp.quit()
    raw = bio.getvalue()
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")

def upload_file_content(filename, content):
    ftp = get_ftp_connection()
    try:
        bio = io.BytesIO(content.encode("utf-8"))
        ftp.storbinary(f"STOR {filename}", bio)
    finally:
        ftp.quit()

def create_backup(filename, content):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_name = f"{filename}.{timestamp}.bak"
    upload_file_content(backup_name, content)
    st.session_state.backup_log.append(backup_name)
    return backup_name

def search_serpapi(query, serpapi_key):
    if not serpapi_key:
        return ""
    try:
        params = {
            "engine": "google",
            "q": query,
            "api_key": serpapi_key,
            "num": 3
        }
        resp = requests.get("https://serpapi.com/search", params=params, timeout=10)
        data = resp.json()
        snippets = []
        for res in data.get("organic_results", [])[:3]:
            title = res.get("title", "")
            snippet = res.get("snippet", "")
            snippets.append(f"- {title}: {snippet}")
        return "\n".join(snippets)
    except Exception as e:
        return f"(SerpAPI search skipped: {e})"

def ask_openai_for_edit(openai_key, instruction, filename, current_code, search_context=""):
    client = OpenAI(api_key=openai_key)
    system_prompt = (
        "You are an expert web developer modernizing a 24-year-old website (www.wilsdomain.com). "
        "The user will give step-by-step instructions to update a specific file. "
        "Carefully apply ONLY the requested step while preserving working links, core content, "
        "and compatibility unless asked to replace them. "
        "Return your response in two clearly marked sections:\n"
        "1. EXPLANATION: A short, simple explanation of what you changed in this step.\n"
        "2. UPDATED_CODE: The complete, ready-to-save file content wrapped inside ```code ... ``` blocks."
    )
    user_prompt = f"Target File: {filename}\n"
    if search_context:
        user_prompt += f"\nWeb Research Context (SerpAPI):\n{search_context}\n"
    user_prompt += f"\nUser Instruction (Step {st.session_state.step_count + 1}):\n{instruction}\n"
    user_prompt += f"\nCurrent File Content:\n```\n{current_code}\n```"

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
        temperature=0.2
    )
    reply = response.choices[0].message.content

    explanation = reply
    new_code = current_code

    if "```" in reply:
        parts = reply.split("```")
        explanation = parts[0].replace("EXPLANATION:", "").strip()
        code_block = parts[1]
        lines = code_block.splitlines()
        if lines and lines[0].strip().lower() in ["code", "html", "css", "js", "javascript", "php", "python", "txt"]:
            new_code = "\n".join(lines[1:])
        else:
            new_code = code_block.strip()

    return explanation, new_code

with st.sidebar:
    st.header("🔑 1. API Keys")
    openai_key = st.text_input("OpenAI API Key", type="password", placeholder="sk-...")
    serpapi_key = st.text_input("SerpAPI API Key (Optional)", type="password", placeholder="Your SerpAPI key")
    use_web_search = st.checkbox("Use SerpAPI for modern web standards/design lookup", value=False)

    st.divider()
    st.header("🌐 2. Website Login (Permission Gate)")
    st.info("The app will NEVER connect or touch www.wilsdomain.com until you explicitly grant permission below.")

    ftp_host = st.text_input("FTP Host", value="ftp.wilsdomain.com")
    ftp_port = st.number_input("FTP Port", value=21, step=1)
    ftp_user = st.text_input("FTP Username")
    ftp_pass = st.text_input("FTP Password", type="password")
    ftp_dir = st.text_input("Website Root Folder", value="/public_html")

    grant_permission = st.checkbox("I grant permission for this app to log into www.wilsdomain.com and read/modify files.")

    col_conn1, col_conn2 = st.columns(2)
    with col_conn1:
        if st.button("🔓 Connect", disabled=not grant_permission, use_container_width=True):
            if not ftp_host or not ftp_user or not ftp_pass:
                st.error("Please enter FTP host, username, and password.")
            else:
                try:
                    st.session_state.ftp_host = ftp_host
                    st.session_state.ftp_port = ftp_port
                    st.session_state.ftp_user = ftp_user
                    st.session_state.ftp_pass = ftp_pass
                    st.session_state.ftp_dir = ftp_dir
                    files = list_remote_files()
                    st.session_state.files_list = files
                    st.session_state.ftp_connected = True
                    st.success("Connected to www.wilsdomain.com!")
                except Exception as e:
                    st.error(f"Connection failed: {e}")

    with col_conn2:
        if st.button("🔒 Disconnect", disabled=not st.session_state.ftp_connected, use_container_width=True):
            st.session_state.ftp_connected = False
            st.session_state.files_list = []
            st.session_state.selected_file = None
            st.warning("Disconnected from server.")

    if st.session_state.backup_log:
        st.divider()
        st.subheader("🛡️ Automatic Backups Created")
        for b in st.session_state.backup_log:
            st.caption(f"✅ {b}")

st.title("🛠️ WilsDomain.com Step-by-Step Upgrade Studio")
st.caption("Attentively waiting for your instructions. Nothing changes on your live website until you stop the project and approve the work.")

if not st.session_state.ftp_connected:
    st.warning("👈 Step 1: Enter your API keys and FTP login in the sidebar, check the permission box, and click **Connect**.")
    st.stop()

col_left, col_right = st.columns([1, 2])

with col_left:
    st.subheader("📁 Website Files")
    if st.button("🔄 Refresh File List"):
        try:
            st.session_state.files_list = list_remote_files()
        except Exception as e:
            st.error(f"Could not refresh files: {e}")

    selected = st.selectbox(
        "Choose a file to inspect & modify:",
        options=st.session_state.files_list,
        index=0 if st.session_state.files_list else None
    )

    if selected and selected != st.session_state.selected_file:
        if st.button("📂 Load Selected File", use_container_width=True):
            try:
                content = download_file_content(selected)
                st.session_state.selected_file = selected
                st.session_state.original_content = content
                st.session_state.proposed_content = content
                st.session_state.chat_history = []
                st.session_state.project_active = True
                st.session_state.project_stopped = False
                st.session_state.project_approved = False
                st.session_state.step_count = 0
                st.rerun()
            except Exception as e:
                st.error(f"Error loading {selected}: {e}")

    if st.session_state.selected_file:
        st.divider()
        st.subheader("🎛️ Project Controls")
        st.write(f"**Active File:** `{st.session_state.selected_file}`")
        st.write(f"**Completed Steps:** {st.session_state.step_count}")

        if not st.session_state.project_stopped:
            if st.button("🛑 Stop Working on Project", type="secondary", use_container_width=True):
                st.session_state.project_stopped = True
                st.session_state.project_active = False
                st.rerun()
        else:
            st.info("⏸️ Project stopped. Please review the changes on the right and approve or discard.")
            if st.button("✅ Approve & Publish to Website", type="primary", use_container_width=True):
                try:
                    bak = create_backup(st.session_state.selected_file, st.session_state.original_content)
                    upload_file_content(st.session_state.selected_file, st.session_state.proposed_content)
                    st.session_state.original_content = st.session_state.proposed_content
                    st.session_state.project_approved = True
                    st.success(f"🎉 Published `{st.session_state.selected_file}`! Backup saved as `{bak}`.")
                except Exception as e:
                    st.error(f"Publish failed: {e}")

            if st.button("↩️ Resume Editing (Continue Steps)", use_container_width=True):
                st.session_state.project_stopped = False
                st.session_state.project_active = True
                st.rerun()

with col_right:
    if not st.session_state.selected_file:
        st.info("👈 Select a file on the left and click **Load Selected File** to start a project.")
    else:
        tab_chat, tab_diff, tab_code = st.tabs(["💬 Step-by-Step Instructions", "🔍 Before & After Diff", "📄 Live Draft Code"])

        with tab_chat:
            for msg in st.session_state.chat_history:
                with st.chat_message(msg["role"]):
                    st.markdown(msg["content"])

            if st.session_state.project_stopped:
                st.warning("🛑 You stopped this project. Click **Approve & Publish to Website** on the left to save your work, or click **Resume Editing** to keep giving instructions.")
            else:
                instruction = st.chat_input("Tell me what to change next on this file (e.g., 'Make it mobile-friendly with modern CSS')...")
                if instruction:
                    if not openai_key:
                        st.error("Please enter your OpenAI API Key in the sidebar first.")
                    else:
                        st.session_state.chat_history.append({"role": "user", "content": instruction})
                        with st.spinner("Working on your step..."):
                            search_notes = ""
                            if use_web_search and serpapi_key:
                                search_notes = search_serpapi(instruction, serpapi_key)
                            try:
                                explanation, updated_code = ask_openai_for_edit(
                                    openai_key=openai_key,
                                    instruction=instruction,
                                    filename=st.session_state.selected_file,
                                    current_code=st.session_state.proposed_content,
                                    search_context=search_notes
                                )
                                st.session_state.proposed_content = updated_code
                                st.session_state.step_count += 1
                                assistant_msg = (
                                    f"**Step {st.session_state.step_count} Complete:** {explanation}\n\n"
                                    f"*Waiting for your next instruction, or click **Stop Working on Project** when ready to approve.*"
                                )
                                st.session_state.chat_history.append({"role": "assistant", "content": assistant_msg})
                                st.rerun()
                            except Exception as e:
                                st.error(f"AI processing error: {e}")

        with tab_diff:
            st.subheader("Changes Made So Far (Original vs. Draft)")
            diff = difflib.unified_diff(
                st.session_state.original_content.splitlines(),
                st.session_state.proposed_content.splitlines(),
                fromfile="Original (Live on Server)",
                tofile="Draft (Pending Your Approval)",
                lineterm=""
            )
            diff_text = "\n".join(diff)
            if diff_text:
                st.code(diff_text, language="diff")
            else:
                st.info("No changes made to the file yet.")

        with tab_code:
            st.subheader(f"Current Working Draft: {st.session_state.selected_file}")
            edited_manual = st.text_area(
                "You can also manually tweak the draft code here:",
                value=st.session_state.proposed_content,
                height=450
            )
            if edited_manual != st.session_state.proposed_content:
                st.session_state.proposed_content = edited_manual
