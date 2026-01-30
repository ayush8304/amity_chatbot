# import streamlit as st
# import requests
# import uuid
# from datetime import datetime

# # Configure page
# st.set_page_config(
#     page_title="AI Student Counselling Chatbot",
#     page_icon="🎓",
#     layout="centered"
# )

# # Backend API URL - UPDATE THIS TO YOUR FASTAPI SERVER
# BACKEND_URL = "https://amity-chatbot-api-main.softsensor.ai"
# MESSAGE_ENDPOINT = f"{BACKEND_URL}/api/chat/message"

# # >>> ADDED: Lead capture API config (ONLY name, email, phone will be sent)
# LEAD_API_URL = "https://your-lead-api.example.com/leads"  # TODO: replace with your actual endpoint
# LEAD_API_TIMEOUT = 12  # seconds
# LEAD_API_RETRIES = 1   # simple retry for robustness

# # Initialize session state
# if "session_id" not in st.session_state:
#     # Generate unique session ID for this chat session
#     st.session_state.session_id = str(uuid.uuid4())
# if "messages" not in st.session_state:
#     # Initialize empty chat history
#     st.session_state.messages = []

# if "campus" not in st.session_state:
#     # Default campus - change this or make it selectable
#     st.session_state.campus = None

# # >>> ADDED: Onboarding state to gate chat until form is submitted
# if "profile_submitted" not in st.session_state:
#     st.session_state.profile_submitted = False
# if "user_profile" not in st.session_state:
#     st.session_state.user_profile = None
# # prevent double submits
# if "is_submitting_profile" not in st.session_state:
#     st.session_state.is_submitting_profile = False

# # >>> ADDED: Small helpers (validation + post)
# def _valid_name(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return 2 <= len(s) <= 80 and re.fullmatch(r"[A-Za-zÀ-ž''.\- ]+", s) is not None

# def _valid_phone(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     # Accept optional + then 10-15 digits
#     return re.fullmatch(r"\+?\d{10,15}", s) is not None

# def _valid_email(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", s) is not None

# def _post_lead(payload: dict) -> tuple[bool, str]:
#     """
#     Returns (ok, message). Sends only {name, email, phone}.
#     Retries once (configurable) on network errors/timeouts.
#     """
#     last_err = ""
#     for attempt in range(LEAD_API_RETRIES + 1):
#         try:
#             resp = requests.post(
#                 LEAD_API_URL,
#                 json=payload,
#                 headers={"Content-Type": "application/json"},
#                 timeout=LEAD_API_TIMEOUT
#             )
#             if 200 <= resp.status_code < 300:
#                 return True, "OK"
#             # non-2xx
#             body_excerpt = ""
#             try:
#                 body_excerpt = resp.text[:300]
#             except Exception:
#                 pass
#             last_err = f"Lead API error: HTTP {resp.status_code}. {body_excerpt}"
#         except requests.exceptions.Timeout:
#             last_err = "Lead API request timed out."
#         except requests.exceptions.ConnectionError:
#             last_err = "Cannot reach the Lead API (connection error)."
#         except Exception as e:
#             last_err = f"Unexpected error: {e}"
#     return False, last_err

# # >>> ADDED: Onboarding modal using st.dialog with graceful fallback
# def _render_onboarding_modal():
#     """
#     Uses st.dialog when available (Streamlit ≥ 1.33).
#     Falls back to a CSS overlay card if st.dialog is not present.
#     """
#     use_dialog = hasattr(st, "dialog")

#     def _form_content():
#         st.subheader("👋 Quick setup")
#         st.caption("Please share your details to continue to the counseling chat.")

#         # Defaults if user comes back
#         default_name = (st.session_state.user_profile or {}).get("name", "")
#         default_phone = (st.session_state.user_profile or {}).get("phone", "")
#         default_email = (st.session_state.user_profile or {}).get("email", "")

#         with st.form("onboarding_form", clear_on_submit=False, border=False):
#             name = st.text_input("Full Name *", value=default_name, placeholder="e.g., Ananya Sharma")
#             phone = st.text_input("Phone Number *", value=default_phone, placeholder="+91XXXXXXXXXX or 10-15 digits")
#             email = st.text_input("Email *", value=default_email, placeholder="you@example.com")

#             col_a, col_b = st.columns([1, 1])
#             with col_a:
#                 submit = st.form_submit_button(
#                     "Continue",
#                     disabled=st.session_state.is_submitting_profile
#                 )
#             with col_b:
#                 st.caption("Your details are used to create a session for counseling.")

#         if submit and not st.session_state.is_submitting_profile:
#             errs = []
#             if not _valid_name(name):
#                 errs.append("• Enter a valid name (2-80 chars).")
#             if not _valid_phone(phone):
#                 errs.append("• Enter a valid phone (+ optional, 10-15 digits).")
#             if not _valid_email(email):
#                 errs.append("• Enter a valid email address.")

#             if errs:
#                 st.error("Please fix the following:\n" + "\n".join(errs))
#             else:
#                 st.session_state.is_submitting_profile = True
#                 st.session_state.user_profile = {
#                     "name": name.strip(),
#                     "phone": phone.strip(),
#                     "email": email.strip(),
#                 }
#                 ok, msg = _post_lead(st.session_state.user_profile)
#                 st.session_state.is_submitting_profile = False
#                 if ok:
#                     st.success("Thanks! You can start chatting now.")
#                     st.session_state.profile_submitted = True
#                     st.rerun()
#                 else:
#                     st.error(msg)

#     if use_dialog:
#         @st.dialog("Let's get you set up", width="large")
#         def _dialog():
#             _form_content()
#         _dialog()
#     else:
#         # Fallback overlay
#         st.markdown(
#             """
#             <style>
#               .overlay { position: fixed; inset: 0; background: rgba(0,0,0,0.35); z-index: 10000;
#                          display: flex; align-items: center; justify-content: center; }
#               .card { width: min(560px, 92vw); background: white; padding: 1.25rem 1.25rem 1.5rem;
#                       border-radius: 16px; box-shadow: 0 10px 30px rgba(0,0,0,0.25); }
#             </style>
#             <div class="overlay"><div class="card">
#             """,
#             unsafe_allow_html=True
#         )
#         _form_content()
#         st.markdown("</div></div>", unsafe_allow_html=True)

# # App header
# st.title("🎓 AI Student Counseling")
# st.caption(f"Session ID: {st.session_state.session_id[:8]}...")

# # Campus selection in sidebar (only shown once at start)
# with st.sidebar:
#     st.header("⚙️ Session Settings")
#     # Campus selector
#     campus_options = [
#         "Noida"
#     ]
#     selected_campus = st.selectbox(
#         "Select Campus:",
#         options=campus_options,
#         index=0 if st.session_state.campus is None else campus_options.index(st.session_state.campus),
#         key="campus_selector"
#     )
#     st.session_state.campus = selected_campus
#     st.markdown("---")
#     # Session info
#     st.subheader("📊 Session Info")
#     st.info(f"**Campus:** {st.session_state.campus}")
#     st.info(f"**Messages:** {int(len(st.session_state.messages)/2)}")
#     st.markdown("---")
#     # Backend status check
#     st.subheader("📡 Backend Status")
#     try:
#         health_check = requests.get(f"{BACKEND_URL}/health", timeout=5)
#         if health_check.status_code == 200:
#             st.success("✅ Connected")
#         else:
#             st.error("❌ Not responding")
#     except:
#         st.error("❌ Offline")
#     st.markdown("---")
#     # Clear chat button
#     if st.button("🗑️ Clear Chat History", use_container_width=True):
#         st.session_state.messages = []
#         # Generate new session ID for fresh conversation
#         st.session_state.session_id = str(uuid.uuid4())
#         st.rerun()

# # >>> ADDED: Gate the chat UI until onboarding is completed (always opens modal until success)
# if not st.session_state.profile_submitted:
#     _render_onboarding_modal()
#     st.stop()

# # Display chat history
# for message in st.session_state.messages:
#     with st.chat_message(message["role"]):
#         st.markdown(message["content"])

# # Chat input
# if prompt := st.chat_input("Ask your question here..."):
#     # Add user message to chat history
#     st.session_state.messages.append({
#         "role": "user",
#         "content": prompt
#     })
#     # Display user message
#     with st.chat_message("user"):
#         st.markdown(prompt)
#     # Get AI response
#     with st.chat_message("assistant"):
#         with st.spinner("Thinking..."):
#             try:
#                 # Prepare request payload matching your API
#                 payload = {
#                     "content": prompt,
#                     "session_id": st.session_state.session_id,
#                     "campus": st.session_state.campus
#                 }
#                 # Call your FastAPI endpoint
#                 response = requests.post(
#                     MESSAGE_ENDPOINT,
#                     json=payload,
#                     headers={"Content-Type": "application/json"},
#                     timeout=60
#                 )
#                 if response.status_code == 200:
#                     # Parse response
#                     response_data = response.json()
#                     # Extract AI message (adjust based on your ChatResponse model)
#                     # Common patterns: response_data["message"], response_data["response"], etc.
#                     ai_message = (
#                         response_data.get("message") or 
#                         response_data.get("response") or 
#                         response_data.get("content") or
#                         str(response_data)
#                     )
#                     # Display AI response
#                     st.markdown(ai_message)
#                     # Add to chat history
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": ai_message
#                     })
#                     # Force rerun to update sidebar counter
#                     st.rerun()
#                 else:
#                     error_msg = f"❌ Error: API returned status {response.status_code}"
#                     st.error(error_msg)
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": error_msg
#                     })
#                     st.rerun()
#             except requests.exceptions.ConnectionError:
#                 error_msg = "❌ Cannot connect to backend. Make sure FastAPI server is running on port 8000."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()
#             except requests.exceptions.Timeout:
#                 error_msg = "⏱️ Request timed out. The query might be taking too long to process."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()
#             except Exception as e:
#                 error_msg = f"❌ Unexpected error: {str(e)}"
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()

# # Footer
# st.markdown("---")
# st.caption("💡 Tip: Use the sidebar to clear chat history or change campus")

# =================================================================================================



# import streamlit as st
# import requests
# import uuid
# from datetime import datetime

# # Configure page
# st.set_page_config(
#     page_title="AI Student Counselling Chatbot",
#     page_icon="🎓",
#     layout="centered"
# )

# # Backend API URL - UPDATE THIS TO YOUR FASTAPI SERVER
# BACKEND_URL = "https://amity-chatbot-api-main.softsensor.ai"
# MESSAGE_ENDPOINT = f"{BACKEND_URL}/api/chat/message"

# # ===== Lead capture API (ONLY name, email, phone will be sent)
# # Leave empty "" to skip POST and proceed (frontend first)
# LEAD_API_URL = "https://amity-chatbot-api-main.softsensor.ai/api/chat/leads"  # For main URL
# # LEAD_API_URL = "http://0.0.0.0:8080/api/chat/leads" # For Local URL

# LEAD_API_TIMEOUT = 12
# LEAD_API_RETRIES = 0          # increase to 1-2 if you want basic retries
# ALLOW_PROCEED_ON_POST_FAILURE = True

# # Initialize session state
# if "session_id" not in st.session_state:
#     # Generate unique session ID for this chat session
#     st.session_state.session_id = str(uuid.uuid4())
# if "messages" not in st.session_state:
#     # Initialize empty chat history
#     st.session_state.messages = []

# if "campus" not in st.session_state:
#     # Default campus - change this or make it selectable
#     st.session_state.campus = None

# # ----- Onboarding state to gate chat until form is submitted
# if "profile_submitted" not in st.session_state:
#     st.session_state.profile_submitted = False
# if "user_profile" not in st.session_state:
#     st.session_state.user_profile = None
# if "is_submitting_profile" not in st.session_state:
#     st.session_state.is_submitting_profile = False


# # ===== Validators
# def _valid_name(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return 2 <= len(s) <= 80 and re.fullmatch(r"[A-Za-zÀ-ž''.\- ]+", s) is not None

# def _valid_phone(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return re.fullmatch(r"\+?\d{10,15}", s) is not None  # optional +, 10-15 digits

# def _valid_email(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", s) is not None


# # ===== Lead POST helper (skips when LEAD_API_URL is empty)
# def _post_lead(payload: dict) -> tuple[bool, str]:
#     if not LEAD_API_URL or not LEAD_API_URL.strip():
#         return True, "Lead API not configured; skipping POST."

#     last_err = ""
#     tries = max(1, LEAD_API_RETRIES + 1)
#     for _ in range(tries):
#         try:
#             resp = requests.post(
#                 LEAD_API_URL,
#                 json=payload,
#                 headers={"Content-Type": "application/json"},
#                 timeout=LEAD_API_TIMEOUT
#             )
#             if 200 <= resp.status_code < 300:
#                 return True, "OK"
#             excerpt = ""
#             try:
#                 excerpt = (resp.text or "")[:300]
#             except Exception:
#                 pass
#             last_err = f"Lead API error: HTTP {resp.status_code}. {excerpt}"
#         except requests.exceptions.Timeout:
#             last_err = "Lead API request timed out."
#         except requests.exceptions.ConnectionError:
#             last_err = "Cannot reach the Lead API (connection error)."
#         except Exception as e:
#             last_err = f"Unexpected error: {e}"
#     return False, last_err


# # ===== Onboarding modal (native st.dialog) with close/X removed via CSS
# def _render_onboarding_modal():
#     # Hide the dialog close button (X) cleanly
#     st.markdown(
#         """
#         <style>
#           /* Remove the st.dialog close button */
#           [data-testid="stDialog"] [data-testid="stDialogCloseButton"] {
#             display: none !important;
#           }
#           /* Optional: slightly darken overlay for focus */
#           [data-testid="stDialogOverlay"] {
#             background-color: rgba(0,0,0,0.45) !important;
#           }
#         </style>
#         """,
#         unsafe_allow_html=True,
#     )

#     @st.dialog("Let's get you set up", width="large")
#     def _dialog():
#         st.subheader("👋 Quick setup")
#         st.caption("Please share your details to continue to the counseling chat.")

#         defaults = st.session_state.user_profile or {}
#         default_name = defaults.get("name", "")
#         default_phone = defaults.get("phone", "")
#         default_email = defaults.get("email", "")

#         # Note: omit 'border' arg for compatibility across Streamlit versions
#         with st.form("onboarding_form", clear_on_submit=False):
#             name = st.text_input("Full Name *", value=default_name, placeholder="e.g., Ananya Sharma")
#             phone = st.text_input("Phone Number *", value=default_phone, placeholder="+91XXXXXXXXXX or 10-15 digits")
#             email = st.text_input("Email *", value=default_email, placeholder="you@example.com")

#             c1, c2 = st.columns([1, 1])
#             with c1:
#                 submit = st.form_submit_button(
#                     "Continue",
#                     disabled=st.session_state.is_submitting_profile
#                 )
#             with c2:
#                 st.caption("Your details help us personalise your session.")

#         if submit and not st.session_state.is_submitting_profile:
#             errs = []
#             if not _valid_name(name):
#                 errs.append("• Enter a valid name (2-80 chars).")
#             if not _valid_phone(phone):
#                 errs.append("• Enter a valid phone (+ optional, 10-15 digits).")
#             if not _valid_email(email):
#                 errs.append("• Enter a valid email address.")

#             if errs:
#                 st.error("Please fix the following:\n" + "\n".join(errs))
#             else:
#                 st.session_state.is_submitting_profile = True
#                 st.session_state.user_profile = {
#                     "name": name.strip(),
#                     "phone": phone.strip(),
#                     "email": email.strip(),
#                 }
#                 ok, msg = _post_lead(st.session_state.user_profile)
#                 st.session_state.is_submitting_profile = False

#                 if ok:
#                     if not LEAD_API_URL or not LEAD_API_URL.strip():
#                         st.info("Lead API not configured; continuing to chat.")
#                     else:
#                         st.success("Thanks! You can start chatting now.")
#                     st.session_state.profile_submitted = True
#                     st.rerun()
#                 else:
#                     if ALLOW_PROCEED_ON_POST_FAILURE:
#                         st.warning(msg + " Proceeding without recording lead.")
#                         st.session_state.profile_submitted = True
#                         st.rerun()
#                     else:
#                         st.error(msg)

#     _dialog()


# # App header
# st.title("🎓 AI Student Counseling")
# st.caption(f"Session ID: {st.session_state.session_id[:8]}...")

# # Campus selection in sidebar (only shown once at start)
# with st.sidebar:
#     st.header("⚙️ Session Settings")
#     # Campus selector
#     campus_options = [
#         "Noida"
#     ]
#     selected_campus = st.selectbox(
#         "Select Campus:",
#         options=campus_options,
#         index=0 if st.session_state.campus is None else campus_options.index(st.session_state.campus),
#         key="campus_selector"
#     )
#     st.session_state.campus = selected_campus
#     st.markdown("---")
#     # Session info
#     st.subheader("📊 Session Info")
#     st.info(f"**Campus:** {st.session_state.campus}")
#     st.info(f"**Messages:** {int(len(st.session_state.messages)/2)}")
#     st.markdown("---")
#     # Backend status check
#     st.subheader("📡 Backend Status")
#     try:
#         health_check = requests.get(f"{BACKEND_URL}/health", timeout=5)
#         if health_check.status_code == 200:
#             st.success("✅ Connected")
#         else:
#             st.error("❌ Not responding")
#     except:
#         st.error("❌ Offline")
#     st.markdown("---")
#     # Clear chat button
#     if st.button("🗑️ Clear Chat History", use_container_width=True):
#         st.session_state.messages = []
#         # Generate new session ID for fresh conversation
#         st.session_state.session_id = str(uuid.uuid4())
#         st.rerun()

# # ===== Gate the chat UI until onboarding is completed
# if not st.session_state.profile_submitted:
#     # Use the native modal (no custom overlay, no stray white bar)
#     _render_onboarding_modal()
#     st.stop()

# # Display chat history
# for message in st.session_state.messages:
#     with st.chat_message(message["role"]):
#         st.markdown(message["content"])

# # Chat input
# if prompt := st.chat_input("Ask your question here..."):
#     # Add user message to chat history
#     st.session_state.messages.append({
#         "role": "user",
#         "content": prompt
#     })
#     # Display user message
#     with st.chat_message("user"):
#         st.markdown(prompt)
#     # Get AI response
#     with st.chat_message("assistant"):
#         with st.spinner("Thinking..."):
#             try:
#                 # Prepare request payload matching your API
#                 payload = {
#                     "content": prompt,
#                     "session_id": st.session_state.session_id,
#                     "campus": st.session_state.campus
#                 }
#                 # Call your FastAPI endpoint
#                 response = requests.post(
#                     MESSAGE_ENDPOINT,
#                     json=payload,
#                     headers={"Content-Type": "application/json"},
#                     timeout=60
#                 )
#                 if response.status_code == 200:
#                     # Parse response
#                     response_data = response.json()
#                     # Extract AI message
#                     ai_message = (
#                         response_data.get("message") or
#                         response_data.get("response") or
#                         response_data.get("content") or
#                         str(response_data)
#                     )
#                     # Display AI response
#                     st.markdown(ai_message)
#                     # Add to chat history
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": ai_message
#                     })
#                     # Force rerun to update sidebar counter
#                     st.rerun()
#                 else:
#                     error_msg = f"❌ Error: API returned status {response.status_code}"
#                     st.error(error_msg)
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": error_msg
#                     })
#                     st.rerun()
#             except requests.exceptions.ConnectionError:
#                 error_msg = "❌ Cannot connect to backend. Make sure FastAPI server is running on port 8000."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()
#             except requests.exceptions.Timeout:
#                 error_msg = "⏱️ Request timed out. The query might be taking too long to process."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()
#             except Exception as e:
#                 error_msg = f"❌ Unexpected error: {str(e)}"
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg
#                 })
#                 st.rerun()

# # Footer
# st.markdown("---")
# st.caption("💡 Tip: Use the sidebar to clear chat history or change campus")












# # ================================FEEDBACK BLOCK (COMMENTED OUT)=================================

# import streamlit as st
# import requests
# import uuid
# from datetime import datetime

# # Configure page
# st.set_page_config(
#     page_title="Amity Chat-Bot",
#     page_icon="🎓",
#     layout="centered"
# )

# # Backend API URL - UPDATE THIS TO YOUR FASTAPI SERVER
# BACKEND_URL = "http://0.0.0.0:8080"
# # BACKEND_URL = "https://chat-api.amity.edu/"
# MESSAGE_ENDPOINT = f"{BACKEND_URL}/api/chat/message"

# # ===== Lead capture API (ONLY name, email, phone will be sent)
# # Leave empty "" to skip POST and proceed (frontend first)
# # LEAD_API_URL = "https://chat-api.amity.edu/api/chat/leads"  # For main URL
# LEAD_API_URL = "http://0.0.0.0:8080/api/chat/leads" # For Local URL

# LEAD_API_TIMEOUT = 12
# LEAD_API_RETRIES = 0          # increase to 1-2 if you want basic retries
# ALLOW_PROCEED_ON_POST_FAILURE = True

# # >>> ADDED: (optional) prepare a feedback endpoint if you add one later
# FEEDBACK_API_URL = ""  # e.g., f"{BACKEND_URL}/api/chat/feedback" — leave "" to store locally only

# # Initialize session state
# if "session_id" not in st.session_state:
#     # Generate unique session ID for this chat session
#     st.session_state.session_id = str(uuid.uuid4())
# if "messages" not in st.session_state:
#     # Initialize empty chat history
#     st.session_state.messages = []

# if "campus" not in st.session_state:
#     # Default campus - change this or make it selectable
#     st.session_state.campus = None

# # ----- Onboarding state to gate chat until form is submitted
# if "profile_submitted" not in st.session_state:
#     st.session_state.profile_submitted = False
# if "user_profile" not in st.session_state:
#     st.session_state.user_profile = None
# if "is_submitting_profile" not in st.session_state:
#     st.session_state.is_submitting_profile = False

# # >>> ADDED: feedback store (message_id -> "up" | "down")
# if "feedback" not in st.session_state:
#     st.session_state.feedback = {}

# # ===== Validators
# def _valid_name(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return 2 <= len(s) <= 80 and re.fullmatch(r"[A-Za-zÀ-ž''.\- ]+", s) is not None

# def _valid_phone(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return re.fullmatch(r"\+?\d{10,15}", s) is not None  # optional +, 10-15 digits

# def _valid_email(s: str) -> bool:
#     import re
#     s = (s or "").strip()
#     return re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", s) is not None

# # ===== Lead POST helper (skips when LEAD_API_URL is empty)
# def _post_lead(payload: dict) -> tuple[bool, str]:
    

#     last_err = ""
#     tries = max(1, LEAD_API_RETRIES + 1)
#     for _ in range(tries):
#         try:
#             resp = requests.post(
#                 LEAD_API_URL,
#                 json=payload,
#                 headers={"Content-Type": "application/json"},
#                 timeout=LEAD_API_TIMEOUT
#             )
#             if 200 <= resp.status_code < 300:
#                 return True, "OK"
#             excerpt = ""
#             try:
#                 excerpt = (resp.text or "")[:300]
#             except Exception:
#                 pass
#             last_err = f"Lead API error: HTTP {resp.status_code}. {excerpt}"
#         except requests.exceptions.Timeout:
#             last_err = "Lead API request timed out."
#         except requests.exceptions.ConnectionError:
#             last_err = "Cannot reach the Lead API (connection error)."
#         except Exception as e:
#             last_err = f"Unexpected error: {e}"
#     return False, last_err

# # ===== Onboarding modal (native st.dialog) with close/X removed via CSS
# def _render_onboarding_modal():
#     # Hide the dialog close button (X) cleanly
#     st.markdown(
#         """
#         <style>
#           /* Remove the st.dialog close button */
#           [data-testid="stDialog"] [data-testid="stDialogCloseButton"] {
#             display: none !important;
#           }
#           /* Optional: slightly darken overlay for focus */
#           [data-testid="stDialogOverlay"] {
#             background-color: rgba(0,0,0,0.45) !important;
#           }
#         </style>
#         """,
#         unsafe_allow_html=True,
#     )

#     @st.dialog("Let's get you set up", width="large")
#     def _dialog():
#         st.subheader("👋 Quick setup")
#         st.caption("Please share your details to continue to the counseling chat.")

#         defaults = st.session_state.user_profile or {}
#         default_name = defaults.get("name", "")
#         default_phone = defaults.get("phone", "")
#         default_email = defaults.get("email", "")

#         # Note: omit 'border' arg for compatibility across Streamlit versions
#         with st.form("onboarding_form", clear_on_submit=False):
#             name = st.text_input("Full Name *", value=default_name, placeholder="e.g., Ananya Sharma")
#             phone = st.text_input("Phone Number *", value=default_phone, placeholder="+91XXXXXXXXXX or 10-15 digits")
#             email = st.text_input("Email *", value=default_email, placeholder="you@example.com")

#             c1, c2 = st.columns([1, 1])
#             with c1:
#                 submit = st.form_submit_button(
#                     "Continue",
#                     disabled=st.session_state.is_submitting_profile
#                 )
#             with c2:
#                 st.caption("Your details help us personalise your session.")

#         if submit and not st.session_state.is_submitting_profile:
#             errs = []
#             if not _valid_name(name):
#                 errs.append("• Enter a valid name (2-80 chars).")
#             if not _valid_phone(phone):
#                 errs.append("• Enter a valid phone (+ optional, 10-15 digits).")
#             if not _valid_email(email):
#                 errs.append("• Enter a valid email address.")

#             if errs:
#                 st.error("Please fix the following:\n" + "\n".join(errs))
#             else:
#                 st.session_state.is_submitting_profile = True
#                 st.session_state.user_profile = {
#                     "name": name.strip(),
#                     "phone": phone.strip(),
#                     "email": email.strip(),
#                 }
#                 ok, msg = _post_lead(st.session_state.user_profile)
#                 st.session_state.is_submitting_profile = False

#                 if ok:
#                     if not LEAD_API_URL or not LEAD_API_URL.strip():
#                         st.info("Lead API not configured; continuing to chat.")
#                     else:
#                         st.success("Thanks! You can start chatting now.")
#                     st.session_state.profile_submitted = True
#                     st.rerun()
#                 else:
#                     if ALLOW_PROCEED_ON_POST_FAILURE:
#                         st.warning(msg + " Proceeding without recording lead.")
#                         st.session_state.profile_submitted = True
#                         st.rerun()
#                     else:
#                         st.error(msg)

#     _dialog()

# # >>> ADDED: feedback UI per assistant message
# def render_feedback_row(message_id: str):
#     """
#     Renders 👍/👎 for the given assistant message_id.
#     Stores selection in st.session_state.feedback[message_id] = "up" | "down".
#     """
#     # If already given, show the state and disable buttons
#     existing = st.session_state.feedback.get(message_id)
#     col_up, col_down, col_status = st.columns([0.12, 0.12, 0.76])
#     with col_up:
#         up_clicked = st.button("👍", key=f"fb_up_{message_id}", disabled=existing is not None)
#     with col_down:
#         down_clicked = st.button("👎", key=f"fb_down_{message_id}", disabled=existing is not None)
#     with col_status:
#         if existing == "up":
#             st.caption("Thanks for the feedback — marked as **helpful**.")
#         elif existing == "down":
#             st.caption("Thanks — marked as **not helpful**.")
#         else:
#             st.caption("How was this response?")

#     if existing is None:
#         if up_clicked:
#             st.session_state.feedback[message_id] = "up"
#         elif down_clicked:
#             st.session_state.feedback[message_id] = "down"

#     # (Optional) If you add FEEDBACK_API_URL later, you can POST here:
#     # if existing is None and (up_clicked or down_clicked) and FEEDBACK_API_URL:
#     #     try:
#     #         requests.post(FEEDBACK_API_URL, json={
#     #             "session_id": st.session_state.session_id,
#     #             "message_id": message_id,
#     #             "feedback": st.session_state.feedback[message_id],
#     #             "timestamp": datetime.utcnow().isoformat() + "Z"
#     #         }, timeout=8)
#     #     except Exception:
#     #         pass

# # App header
# st.title("🎓 Amity ChatBot")
# st.caption(f"Session ID: {st.session_state.session_id[:8]}...")

# # Campus selection in sidebar (only shown once at start)
# with st.sidebar:
#     st.header("⚙️ Session Settings")
#     # Campus selector
#     campus_options = [
#         "Noida"
#     ]
#     selected_campus = st.selectbox(
#         "Select Campus:",
#         options=campus_options,
#         index=0 if st.session_state.campus is None else campus_options.index(st.session_state.campus),
#         key="campus_selector"
#     )
#     st.session_state.campus = selected_campus
#     st.markdown("---")
#     # Session info
#     st.subheader("📊 Session Info")
#     st.info(f"**Campus:** {st.session_state.campus}")
#     st.info(f"**Messages:** {int(len(st.session_state.messages)/2)}")
#     # >>> ADDED: small peek of feedback count
#     st.info(f"**Feedback given:** {len(st.session_state.feedback)}")
#     st.markdown("---")
#     # Backend status check
#     st.subheader("📡 Backend Status")
#     try:
#         health_check = requests.get(f"{BACKEND_URL}/health", timeout=5)
#         if health_check.status_code == 200:
#             st.success("✅ Connected")
#         else:
#             st.error("❌ Not responding")
#     except:
#         st.error("❌ Offline")
#     st.markdown("---")
#     # Clear chat button
#     if st.button("🗑️ Clear Chat History", use_container_width=True):
#         st.session_state.messages = []
#         # NOTE: we intentionally keep feedback so you can track across a session.
#         # If you want to clear it too, uncomment the next line:
#         # st.session_state.feedback = {}
#         # Generate new session ID for fresh conversation
#         st.session_state.session_id = str(uuid.uuid4())
#         st.rerun()

# # ===== Gate the chat UI until onboarding is completed
# if not st.session_state.profile_submitted:
#     # Use the native modal (no custom overlay, no stray white bar)
#     _render_onboarding_modal()
#     st.stop()

# # Display chat history
# for idx, message in enumerate(st.session_state.messages):
#     with st.chat_message(message["role"]):
#         st.markdown(message["content"])

#         # >>> ADDED: show thumbs for assistant messages
#         if message["role"] == "assistant":
#             # Use existing id if present; else derive a stable id from index
#             msg_id = message.get("id") or f"msg_{idx}"
#             # render_feedback_row(msg_id)

# # Chat input
# if prompt := st.chat_input("Ask your question here..."):
#     # Add user message to chat history
#     st.session_state.messages.append({
#         "role": "user",
#         "content": prompt
#     })
#     # Display user message
#     with st.chat_message("user"):
#         st.markdown(prompt)
#     # Get AI response
#     with st.chat_message("assistant"):
#         with st.spinner("Thinking..."):
#             try:
#                 # Prepare request payload matching your API
#                 payload = {
#                     "content": prompt,
#                     "session_id": st.session_state.session_id,
#                     "campus": st.session_state.campus,
#                     "email" : st.session_state.user_profile.get("email")
#                 }
#                 # Call your FastAPI endpoint
#                 response = requests.post(
#                     MESSAGE_ENDPOINT,
#                     json=payload,
#                     headers={"Content-Type": "application/json"},
#                     timeout=60
#                 )
#                 if response.status_code == 200:
#                     # Parse response
#                     response_data = response.json()
#                     # Extract AI message
#                     ai_message = (
#                         response_data.get("message") or
#                         response_data.get("response") or
#                         response_data.get("content") or
#                         str(response_data)
#                     )
#                     # Display AI response
#                     st.markdown(ai_message)
#                     # >>> ADDED: create a stable id for this assistant message
#                     msg_id = str(uuid.uuid4())
#                     # Add to chat history
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": ai_message,
#                         "id": msg_id  # <<< store id so feedback can be tracked later
#                     })
#                     # Force rerun to update sidebar counter and render feedback buttons
#                     st.rerun()
#                 else:
#                     error_msg = f"❌ Error: API returned status {response.status_code}"
#                     st.error(error_msg)
#                     st.session_state.messages.append({
#                         "role": "assistant",
#                         "content": error_msg,
#                         "id": str(uuid.uuid4())  # still trackable
#                     })
#                     st.rerun()
#             except requests.exceptions.ConnectionError:
#                 error_msg = "❌ Cannot connect to backend. Make sure FastAPI server is running on port 8000."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg,
#                     "id": str(uuid.uuid4())
#                 })
#                 st.rerun()
#             except requests.exceptions.Timeout:
#                 error_msg = "⏱️ Request timed out. The query might be taking too long to process."
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg,
#                     "id": str(uuid.uuid4())
#                 })
#                 st.rerun()
#             except Exception as e:
#                 error_msg = f"❌ Unexpected error: {str(e)}"
#                 st.error(error_msg)
#                 st.session_state.messages.append({
#                     "role": "assistant",
#                     "content": error_msg,
#                     "id": str(uuid.uuid4())
#                 })
#                 st.rerun()

# # Footer
# st.markdown("---")
# st.caption("💡 Tip: Use the sidebar to clear chat history or change campus")




#  No sidebar code 
import streamlit as st
import requests
import uuid
from datetime import datetime

# Configure page
st.set_page_config(
    page_title="Amity Chat-Bot",
    page_icon="🎓",
    layout="centered"
)

# Backend API URL - UPDATE THIS TO YOUR FASTAPI SERVER
BACKEND_URL = "http://0.0.0.0:8080"
# BACKEND_URL = "https://chat-api.amity.edu/"
MESSAGE_ENDPOINT = f"{BACKEND_URL}/api/chat/message"

# ===== Lead capture API (ONLY name, email, phone will be sent)
# Leave empty "" to skip POST and proceed (frontend first)
LEAD_API_URL = "https://chat-api.amity.edu/api/chat/leads"  # For main URL
# LEAD_API_URL = "http://0.0.0.0:8080/api/chat/leads" # For Local URL

LEAD_API_TIMEOUT = 12
LEAD_API_RETRIES = 0          # increase to 1-2 if you want basic retries
ALLOW_PROCEED_ON_POST_FAILURE = True

# >>> ADDED: (optional) prepare a feedback endpoint if you add one later
FEEDBACK_API_URL = ""  # e.g., f"{BACKEND_URL}/api/chat/feedback" — leave "" to store locally only

# Initialize session state
if "session_id" not in st.session_state:
    # Generate unique session ID for this chat session
    st.session_state.session_id = str(uuid.uuid4())

# >>> ADDED: Track if welcome message has been shown
if "welcome_shown" not in st.session_state:
    st.session_state.welcome_shown = False

if "messages" not in st.session_state:
    # Initialize empty chat history
    st.session_state.messages = []

if "campus" not in st.session_state:
    # Default campus - set to Noida
    st.session_state.campus = "Noida"

# ----- Onboarding state to gate chat until form is submitted
if "profile_submitted" not in st.session_state:
    st.session_state.profile_submitted = False
if "user_profile" not in st.session_state:
    st.session_state.user_profile = None
if "is_submitting_profile" not in st.session_state:
    st.session_state.is_submitting_profile = False


# >>> ADDED: Track consent flow
if "onboarding_step" not in st.session_state:
    st.session_state.onboarding_step = 1  # 1 = form, 2 = consent
if "consent_given" not in st.session_state:
    st.session_state.consent_given = None  # None = not decided, True/False = accepted/declined

# # >>> ADDED: feedback store (message_id -> "up" | "down")
# if "feedback" not in st.session_state:
#     st.session_state.feedback = {}

# ===== Validators
def _valid_name(s: str) -> bool:
    import re
    s = (s or "").strip()
    return 2 <= len(s) <= 80 and re.fullmatch(r"[A-Za-zÀ-ž''.\- ]+", s) is not None

def _valid_phone(s: str) -> bool:
    import re
    s = (s or "").strip()
    return re.fullmatch(r"\+?\d{10,15}", s) is not None  # optional +, 10-15 digits

def _valid_email(s: str) -> bool:
    import re
    s = (s or "").strip()
    return re.fullmatch(r"^[^\s@]+@[^\s@]+\.[^\s@]+$", s) is not None

# ===== Lead POST helper (skips when LEAD_API_URL is empty)
def _post_lead(payload: dict) -> tuple[bool, str]:
    

    last_err = ""
    tries = max(1, LEAD_API_RETRIES + 1)
    for _ in range(tries):
        try:
            resp = requests.post(
                LEAD_API_URL,
                json=payload,
                headers={"Content-Type": "application/json"},
                timeout=LEAD_API_TIMEOUT
            )
            if 200 <= resp.status_code < 300:
                return True, "OK"
            excerpt = ""
            try:
                excerpt = (resp.text or "")[:300]
            except Exception:
                pass
            last_err = f"Lead API error: HTTP {resp.status_code}. {excerpt}"
        except requests.exceptions.Timeout:
            last_err = "Lead API request timed out."
        except requests.exceptions.ConnectionError:
            last_err = "Cannot reach the Lead API (connection error)."
        except Exception as e:
            last_err = f"Unexpected error: {e}"
    return False, last_err

# ===== Onboarding modal (native st.dialog) with close/X removed via CSS
def _render_onboarding_modal():
    # Hide the dialog close button (X) cleanly
    st.markdown(
        """
        <style>
          /* Remove the st.dialog close button */
          [data-testid="stDialog"] [data-testid="stDialogCloseButton"] {
            display: none !important;
          }
          /* Optional: slightly darken overlay for focus */
          [data-testid="stDialogOverlay"] {
            background-color: rgba(0,0,0,0.45) !important;
          }
        </style>
        """,
        unsafe_allow_html=True,
    )

    @st.dialog("Let's get you set up", width="large")
    def _dialog():
        st.subheader("👋 Quick setup")
        st.caption("Please share your details to continue to the counseling chat.")

        defaults = st.session_state.user_profile or {}
        default_name = defaults.get("name", "")
        default_phone = defaults.get("phone", "")
        default_email = defaults.get("email", "")

        # Note: omit 'border' arg for compatibility across Streamlit versions
        with st.form("onboarding_form", clear_on_submit=False):
            name = st.text_input("Full Name *", value=default_name, placeholder="e.g., Ananya Sharma")
            phone = st.text_input("Phone Number *", value=default_phone, placeholder="+91XXXXXXXXXX or 10-15 digits")
            email = st.text_input("Email *", value=default_email, placeholder="you@example.com")

            c1, c2 = st.columns([1, 1])
            with c1:
                submit = st.form_submit_button(
                    "Continue",
                    disabled=st.session_state.is_submitting_profile
                )
            with c2:
                st.caption("Your details help us personalise your session.")

        if submit and not st.session_state.is_submitting_profile:
            errs = []
            if not _valid_name(name):
                errs.append("• Enter a valid name (2-80 chars).")
            if not _valid_phone(phone):
                errs.append("• Enter a valid phone (+ optional, 10-15 digits).")
            if not _valid_email(email):
                errs.append("• Enter a valid email address.")

            if errs:
                st.error("Please fix the following:\n" + "\n".join(errs))
            else:
                st.session_state.is_submitting_profile = True
                st.session_state.user_profile = {
                    "name": name.strip(),
                    "phone": phone.strip(),
                    "email": email.strip(),
                }
                ok, msg = _post_lead(st.session_state.user_profile)
                st.session_state.is_submitting_profile = False

                if ok:
                    if not LEAD_API_URL or not LEAD_API_URL.strip():
                        st.info("Lead API not configured; continuing to chat.")
                    else:
                        st.success("Thanks! You can start chatting now.")
                    st.session_state.profile_submitted = True
                    st.rerun()
                else:
                    if ALLOW_PROCEED_ON_POST_FAILURE:
                        st.warning(msg + " Proceeding without recording lead.")
                        st.session_state.profile_submitted = True
                        st.rerun()
                    else:
                        st.error(msg)

    _dialog()


# def _render_onboarding_modal():
#     # Hide the dialog close button (X) cleanly
#     st.markdown(
#         """
#         <style>
#           /* Remove the st.dialog close button */
#           [data-testid="stDialog"] [data-testid="stDialogCloseButton"] {
#             display: none !important;
#           }
#           /* Optional: slightly darken overlay for focus */
#           [data-testid="stDialogOverlay"] {
#             background-color: rgba(0,0,0,0.45) !important;
#           }
#         </style>
#         """,
#         unsafe_allow_html=True,
#     )

#     @st.dialog("Let's get you set up", width="large")
#     def _dialog():
#         # >>> STEP 1: Collect user information
#         if st.session_state.onboarding_step == 1:
#             st.subheader("👋 Quick setup")
#             st.caption("Please share your details to continue to the counseling chat.")

#             defaults = st.session_state.user_profile or {}
#             default_name = defaults.get("name", "")
#             default_phone = defaults.get("phone", "")
#             default_email = defaults.get("email", "")

#             with st.form("onboarding_form", clear_on_submit=False):
#                 name = st.text_input("Full Name *", value=default_name, placeholder="e.g., Ananya Sharma")
#                 phone = st.text_input("Phone Number *", value=default_phone, placeholder="+91XXXXXXXXXX or 10-15 digits")
#                 email = st.text_input("Email *", value=default_email, placeholder="you@example.com")

#                 c1, c2 = st.columns([1, 1])
#                 with c1:
#                     submit = st.form_submit_button(
#                         "Continue",
#                         disabled=st.session_state.is_submitting_profile
#                     )
#                 with c2:
#                     st.caption("Your details help us personalise your session.")

#             if submit and not st.session_state.is_submitting_profile:
#                 errs = []
#                 if not _valid_name(name):
#                     errs.append("• Enter a valid name (2-80 chars).")
#                 if not _valid_phone(phone):
#                     errs.append("• Enter a valid phone (+ optional, 10-15 digits).")
#                 if not _valid_email(email):
#                     errs.append("• Enter a valid email address.")

#                 if errs:
#                     st.error("Please fix the following:\n" + "\n".join(errs))
#                 else:
#                     st.session_state.user_profile = {
#                         "name": name.strip(),
#                         "phone": phone.strip(),
#                         "email": email.strip(),
#                     }
#                     # Move to consent step
#                     st.session_state.onboarding_step = 2
#                     st.rerun()
        
#         # >>> STEP 2: Consent acknowledgment
#         elif st.session_state.onboarding_step == 2:
#             st.subheader("🔒 Privacy & Personalization")
            
#             user_name = st.session_state.user_profile.get("name", "").split()[0]  # First name
            
#             st.markdown(f"""
#             Hi **{user_name}**! 
            
#             We'd like to use your personal information (name, email, and phone number) to provide you with personalized responses and a better counseling experience.
            
#             **By accepting:**
#             - Your information will be used to tailor responses to your needs
#             - We'll be able to provide more relevant course recommendations
#             - Your data will be handled securely and per our privacy policy
            
#             **Please note:** Accepting this consent is required to use the chatbot.
#             """)
            
#             col1, col2 = st.columns(2)
            
#             with col1:
#                 if st.button("✅ Accept & Continue", use_container_width=True, type="primary"):
#                     st.session_state.consent_given = True
#                     st.session_state.is_submitting_profile = True
                    
#                     # Post to lead API with consent
#                     ok, msg = _post_lead(st.session_state.user_profile)
#                     st.session_state.is_submitting_profile = False
                    
#                     if ok:
#                         st.success("Thank you! Starting personalized chat experience...")
#                         st.session_state.profile_submitted = True
#                         st.rerun()
#                     else:
#                         if ALLOW_PROCEED_ON_POST_FAILURE:
#                             st.warning(msg + " Proceeding with personalization enabled.")
#                             st.session_state.profile_submitted = True
#                             st.rerun()
#                         else:
#                             st.error(msg)
            
#             with col2:
#                 if st.button("❌ Decline", use_container_width=True):
#                     st.session_state.consent_given = False
#                     st.session_state.onboarding_step = 3  # Move to decline page
#                     st.rerun()
        
#         # >>> STEP 3: Decline page
#         elif st.session_state.onboarding_step == 3:
#             st.subheader("⚠️ Consent Required")
            
#             st.markdown("""
#             To use the Amity Chatbot, we need your consent to process your personal information 
#             for providing personalized counseling and admission support.
            
#             **Without this consent, we cannot proceed with the chat service.**
            
#             Please reload the page and accept the acknowledgment to continue.
#             """)
            
#             st.info("💡 Tip: Simply refresh your browser to start over.")
            
#             if st.button("🔄 Reload Page", use_container_width=True, type="primary"):
#                 # Reset to initial state
#                 st.session_state.onboarding_step = 1
#                 st.session_state.consent_given = None
#                 st.session_state.user_profile = None
#                 st.rerun()

#     _dialog()




# >>> ADDED: feedback UI per assistant message
def render_feedback_row(message_id: str):
    """
    Renders 👍/👎 for the given assistant message_id.
    Stores selection in st.session_state.feedback[message_id] = "up" | "down".
    """
    # If already given, show the state and disable buttons
    existing = st.session_state.feedback.get(message_id)
    col_up, col_down, col_status = st.columns([0.12, 0.12, 0.76])
    with col_up:
        up_clicked = st.button("👍", key=f"fb_up_{message_id}", disabled=existing is not None)
    with col_down:
        down_clicked = st.button("👎", key=f"fb_down_{message_id}", disabled=existing is not None)
    with col_status:
        if existing == "up":
            st.caption("Thanks for the feedback — marked as **helpful**.")
        elif existing == "down":
            st.caption("Thanks — marked as **not helpful**.")
        else:
            st.caption("How was this response?")

    if existing is None:
        if up_clicked:
            st.session_state.feedback[message_id] = "up"
        elif down_clicked:
            st.session_state.feedback[message_id] = "down"

# App header
st.title("🎓 Amity ChatBot")
st.caption(f"Session ID: {st.session_state.session_id[:8]}...")

# Clear chat button in main area (moved from sidebar)
if st.button("🗑️ Clear Chat History"):
    st.session_state.messages = []
    st.session_state.session_id = str(uuid.uuid4())
    st.rerun()

# ===== Gate the chat UI until onboarding is completed
if not st.session_state.profile_submitted:
    # Use the native modal (no custom overlay, no stray white bar)
    _render_onboarding_modal()
    st.stop()

# >>> ADDED: Show welcome message once after profile is submitted (only for new sessions)
if not st.session_state.welcome_shown:
    welcome_msg = {
        "role": "assistant",
        "content": "Welcome to Amity Chatbot!\nYour course-application journey starts here. I'm here to help answer your admission and program-related questions.",
        "id": str(uuid.uuid4())
    }
    # Only add if messages list is empty (fresh start)
    if len(st.session_state.messages) == 0:
        st.session_state.messages.append(welcome_msg)
    st.session_state.welcome_shown = True

# Display chat history
for idx, message in enumerate(st.session_state.messages):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])

        # >>> ADDED: show thumbs for assistant messages
        if message["role"] == "assistant":
            # Use existing id if present; else derive a stable id from index
            msg_id = message.get("id") or f"msg_{idx}"
            # render_feedback_row(msg_id)

# Chat input
if prompt := st.chat_input("Ask your question here..."):
    # Add user message to chat history
    st.session_state.messages.append({
        "role": "user",
        "content": prompt
    })
    # Display user message
    with st.chat_message("user"):
        st.markdown(prompt)
    # Get AI response
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                # Prepare request payload matching your API
                payload = {
                    "content": prompt,
                    "session_id": st.session_state.session_id,
                    "campus": st.session_state.campus,
                    "email" : st.session_state.user_profile.get("email")
                }
                # Call your FastAPI endpoint
                response = requests.post(
                    MESSAGE_ENDPOINT,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=60
                )
                if response.status_code == 200:
                    # Parse response
                    response_data = response.json()
                    # Extract AI message
                    ai_message = (
                        response_data.get("message") or
                        response_data.get("response") or
                        response_data.get("content") or
                        str(response_data)
                    )
                    # Display AI response
                    st.markdown(ai_message)
                    # >>> ADDED: create a stable id for this assistant message
                    msg_id = str(uuid.uuid4())
                    # Add to chat history
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": ai_message,
                        "id": msg_id  # <<< store id so feedback can be tracked later
                    })
                    # Force rerun to update sidebar counter and render feedback buttons
                    st.rerun()
                else:
                    error_msg = f"❌ Error: API returned status {response.status_code}"
                    st.error(error_msg)
                    st.session_state.messages.append({
                        "role": "assistant",
                        "content": error_msg,
                        "id": str(uuid.uuid4())  # still trackable
                    })
                    st.rerun()
            except requests.exceptions.ConnectionError:
                error_msg = "❌ Cannot connect to backend. Make sure FastAPI server is running on port 8000."
                st.error(error_msg)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_msg,
                    "id": str(uuid.uuid4())
                })
                st.rerun()
            except requests.exceptions.Timeout:
                error_msg = "⏱️ Request timed out. The query might be taking too long to process."
                st.error(error_msg)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_msg,
                    "id": str(uuid.uuid4())
                })
                st.rerun()
            except Exception as e:
                error_msg = f"❌ Unexpected error: {str(e)}"
                st.error(error_msg)
                st.session_state.messages.append({
                    "role": "assistant",
                    "content": error_msg,
                    "id": str(uuid.uuid4())
                })
                st.rerun()

# Footer
st.markdown("---")
st.caption("🎓 Amity University ChatBot")