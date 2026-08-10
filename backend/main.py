import os
import re
import json
import datetime
import asyncio
import websockets
from fastapi import FastAPI, WebSocket
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from dotenv import load_dotenv
from openai import AsyncOpenAI
import httpx
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "..", "mcp_server", "tools"))
from rag_tools import search_knowledge_base
from email_tools import send_email
from calendar_tools import create_calendar_event

load_dotenv()

DEEPGRAM_API_KEY = os.getenv("DEEPGRAM_API_KEY")

DEEPGRAM_URL = (
    "wss://api.deepgram.com/v1/listen"
    "?punctuate=true&interim_results=true&endpointing=800"
    "&vad_events=true&utterance_end_ms=1500&model=nova-2&numerals=true"
)

openai_client = AsyncOpenAI(api_key=os.getenv("OPENAI_API_KEY"))

app = FastAPI()

app.mount("/static", StaticFiles(directory="../frontend"), name="static")


@app.get("/")
async def serve_homepage():
    return FileResponse("../frontend/index.html")


def clean_text_for_speech(text):
    text = re.sub(r'^#{1,6}\s?', '', text, flags=re.MULTILINE)
    text = text.replace('**', '')
    text = text.replace('*', '')
    text = re.sub(r'^-\s+', '', text, flags=re.MULTILINE)
    return text.strip()


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "rag_search",
            "description": "Search the FAST-NUCES knowledge base for relevant information to answer a question about the university.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "The question to search for"}
                },
                "required": ["query"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "send_email_tool",
            "description": "Send an email on behalf of the user, to any valid email address. Only call this tool once you have a clear, complete, valid-looking email address (containing @ and a domain), a subject, and a body. NEVER guess, autocomplete, or reuse an email address from earlier in the conversation unless the user explicitly confirms it again. If the transcribed email address looks incomplete, garbled, or uncertain, read it back to the user and ask them to confirm or repeat it before sending.",
            "parameters": {
                "type": "object",
                "properties": {
                    "to": {"type": "string", "description": "Recipient email address"},
                    "subject": {"type": "string", "description": "Email subject"},
                    "body": {"type": "string", "description": "Email body content"}
                },
                "required": ["to", "subject", "body"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "create_calendar_event_tool",
            "description": "Create a calendar appointment/event. Use this when the user asks to schedule, book, or set up a meeting or appointment. If the user hasn't given a specific date or time, ask them for it before calling this tool.",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Title of the event/appointment"},
                    "date": {"type": "string", "description": "Date in YYYY-MM-DD format"},
                    "time": {"type": "string", "description": "Time in 24-hour HH:MM format"},
                    "duration_minutes": {"type": "integer", "description": "Duration of the event in minutes, default 30"},
                    "description": {"type": "string", "description": "Optional description of the event"},
                    "reminder_minutes_before": {"type": "integer", "description": "How many minutes before the event to send a reminder notification, default 30"}
                },
                "required": ["title", "date", "time"]
            }
        }
    }
]


def execute_tool(name, arguments):
    if name == "rag_search":
        result = search_knowledge_base(arguments["query"])
        if result["status"] == "success" and result["results"]:
            return "\n\n".join(result["results"])
        return "No relevant information found."
    elif name == "send_email_tool":
        result = send_email(arguments["to"], arguments["subject"], arguments["body"])
        if result["status"] == "success":
            return f"Email sent successfully to {arguments['to']}."
        return f"Failed to send email: {result.get('error')}"
    elif name == "create_calendar_event_tool":
        result = create_calendar_event(
            title=arguments["title"],
            date=arguments["date"],
            time=arguments["time"],
            duration_minutes=arguments.get("duration_minutes", 30),
            description=arguments.get("description", ""),
            reminder_minutes_before=arguments.get("reminder_minutes_before", 30)
        )
        print(f"Calendar tool actual result: {result}")
        if result["status"] == "success":
            return f"Appointment '{arguments['title']}' scheduled for {arguments['date']} at {arguments['time']}."
        return f"Failed to create calendar event: {result.get('error')}"
    return "Unknown tool."


@app.websocket("/ws")
async def websocket_endpoint(browser_ws: WebSocket):
    await browser_ws.accept()
    print("Browser connected")

    async def safe_send_text(payload):
        if not connection_active["value"]:
            return
        try:
            await browser_ws.send_text(payload)
        except Exception:
            connection_active["value"] = False
            

    async def safe_send_bytes(payload):
        if not connection_active["value"]:
            return
        try:
            await browser_ws.send_bytes(payload)
        except Exception:
            connection_active["value"] = False
    async def safe_send_text(payload):
        if not connection_active["value"]:
          return
        try:
          await browser_ws.send_text(payload)
        except Exception:
          connection_active["value"] = False

        async def safe_send_bytes(payload):
           if not connection_active["value"]:
             return
           try:
             await browser_ws.send_bytes(payload)
           except Exception:
             connection_active["value"] = False
    try:
        try:
            deepgram_ws = await websockets.connect(
                DEEPGRAM_URL,
                additional_headers={"Authorization": f"Token {DEEPGRAM_API_KEY}"}
            )
        except TypeError:
            deepgram_ws = await websockets.connect(
                DEEPGRAM_URL,
                extra_headers={"Authorization": f"Token {DEEPGRAM_API_KEY}"}
            )
        print("Connected to Deepgram")
    except Exception as e:
        print(f"Failed to connect to Deepgram: {type(e).__name__}: {repr(e)}")
        await browser_ws.send_text(json.dumps({
            "status": "error",
            "error": "Could not connect to the speech service. Please check your internet connection and try again."
        }))
        await browser_ws.close()
        return

    print("Connected to Deepgram")

    session_transcript = {"text": ""}
    latest_interim = {"text": ""}
    current_stream_id = {"id": 0}
    conversation_history = []
    connection_active = {"value": True}

    def extract_and_reset_transcript():
        full_text = (session_transcript["text"] + " " + latest_interim["text"]).strip()
        session_transcript["text"] = ""
        latest_interim["text"] = ""
        return full_text

    async def text_to_speech(text):
        try:
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    "https://api.deepgram.com/v1/speak?model=aura-asteria-en",
                    headers={
                        "Authorization": f"Token {DEEPGRAM_API_KEY}",
                        "Content-Type": "application/json"
                    },
                    json={"text": text}
                )
                audio_bytes = response.content
                print(f"Got {len(audio_bytes)} bytes of audio for: {text[:50]}...")
                return audio_bytes
        except Exception as e:
            print(f"text_to_speech error:, {type(e).__name__}:{repr(e)}")
            return None

    async def stream_llm_response(user_text, my_id):
        try:
            await safe_send_text(json.dumps({"status": "thinking"}))

            if not conversation_history:
                today_str = datetime.date.today().strftime("%A, %B %d, %Y")
                conversation_history.append({
                    "role": "system",
                    "content": (
                        f"Your name is Tania and my name is Maryam. Today's real date is {today_str}. "
                        "Always use this as the actual current date when the user says things like "
                        "'tomorrow', 'today', or 'next week' - never assume any other date. "
                        "You have access to REAL working tools: you can search a knowledge base, "
                        "send actual emails, and create actual calendar events. You are NOT limited "
                        "to drafting or describing these actions - you can actually perform them "
                        "using your tools. Never say you 'can't send emails' or similar - that is "
                        "false, you have a working send_email_tool. If required information (like "
                        "an email address, date, or time) is missing or sounds unclear/garbled in "
                        "what the user said, ask them to clarify or repeat it - do NOT refuse or "
                        "claim inability, just ask a clarifying question and then use the tool once "
                        "you have what you need. For ANY email address, before calling "
                        "send_email_tool, you MUST spell it back letter by letter and symbol by "
                        "symbol (for example: 'username at gmail dot com') and explicitly ask the "
                        "user to confirm this exact spelling is correct. Only call send_email_tool "
                        "after the user confirms the spelled-out version is correct. When scheduling "
                        "calendar events, if the user doesn't specify a reminder time, use the "
                        "default of 30 minutes before - but if they mention a specific reminder "
                        "time, use that instead.also keep the answers precise and to the point and accurate "
                        "IMPORTANT: Once the user confirms a spelled-out email address is correct (by "
"saying 'yes', 'correct', 'that's right', etc.), you MUST immediately call "
"send_email_tool in your NEXT response - do not ask for confirmation again, do "
"not re-spell it again, do not second-guess it further. One confirmation is enough."
"When calling send_email_tool, the 'to' field MUST be formatted as a real email "
"address like 'username@gmail.com' - lowercase, no spaces, using an actual @ "
"symbol and dot, NOT spoken-word format like 'username at gmail dot com'. "
"Convert the spelled-out spoken address into proper email syntax before calling "
"the tool."
                    )
                })

            conversation_history.append({"role": "user", "content": user_text})
            messages = conversation_history

            # Step 1: non-streaming call first, to check if the model wants a tool
            first_response = await openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                tools=TOOLS,
                tool_choice="auto"
            )

            choice = first_response.choices[0]

            if choice.finish_reason == "tool_calls":
                messages.append(choice.message)

                for tool_call in choice.message.tool_calls:
                    tool_name = tool_call.function.name
                    tool_args = json.loads(tool_call.function.arguments)
                    print(f"Calling tool: {tool_name} with args: {tool_args}")

                    tool_result = execute_tool(tool_name, tool_args)

                    messages.append({
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": tool_result
                    })

            # Step 2: stream the final answer (after tool results, if any)
            stream = await openai_client.chat.completions.create(
                model="gpt-4o-mini",
                messages=messages,
                stream=True
            )

            sentence_buffer = ""
            full_reply = ""
            first_chunk = True

            async for chunk in stream:
                if current_stream_id["id"] != my_id:
                    break
                delta = chunk.choices[0].delta.content
                if delta:
                    full_reply += delta
                    if first_chunk:
                        await safe_send_text(json.dumps({"status": "speaking"}))
                        first_chunk = False

                    await safe_send_text(json.dumps({
                        "llm_chunk": delta,
                        "stream_id": my_id
                    }))

                    sentence_buffer += delta

                    if any(sentence_buffer.rstrip().endswith(p) for p in [".", "?", "!"]):
                        text_to_speak = sentence_buffer.strip()
                        sentence_buffer = ""
                        if text_to_speak:
                            audio_bytes = await text_to_speech(clean_text_for_speech(text_to_speak))
                            if audio_bytes and current_stream_id["id"] == my_id:
                                await safe_send_bytes(audio_bytes)

            if sentence_buffer.strip() and current_stream_id["id"] == my_id:
                audio_bytes = await text_to_speech(clean_text_for_speech(sentence_buffer.strip()))
                if audio_bytes and current_stream_id["id"] == my_id:
                    await safe_send_bytes(audio_bytes)

            if current_stream_id["id"] == my_id:
                conversation_history.append({"role": "assistant", "content": full_reply})
                await safe_send_text(json.dumps({"llm_done": True, "status": "listening"}))

        except Exception as e:
            print("stream_llm_response error:", e)

    async def browser_to_deepgram():
        try:
            while True:
                message = await browser_ws.receive()
                if message.get("bytes") is not None:
                    await deepgram_ws.send(message["bytes"])
                elif message.get("text") is not None:
                    try:
                        control = json.loads(message["text"])
                    except json.JSONDecodeError:
                        control = {}
                    if control.get("type") == "end_session":
                        print("End session requested by browser")
                        await deepgram_ws.close()
                        return
        except Exception as e:
            print("browser_to_deepgram stopped:", e)

    async def deepgram_to_browser():
        try:
            async for message in deepgram_ws:
                try:
                    data = json.loads(message)
                except json.JSONDecodeError:
                    print("Non-JSON message from Deepgram:", message)
                    continue

                if not isinstance(data, dict):
                    print("Unexpected Deepgram message shape:", data)
                    continue

                msg_type = data.get("type")

                if msg_type == "UtteranceEnd":
                    full_text = extract_and_reset_transcript()
                    print(f"UtteranceEnd -> sending to LLM: {full_text}")
                    if full_text:
                        current_stream_id["id"] += 1
                        my_id = current_stream_id["id"]
                        asyncio.create_task(stream_llm_response(full_text, my_id))
                    continue

                channel = data.get("channel")
                if not isinstance(channel, dict):
                    continue

                alternatives = channel.get("alternatives", [])
                if not alternatives or not isinstance(alternatives, list):
                    continue

                transcript = alternatives[0].get("transcript", "")
                is_final = data.get("is_final", False)

                if transcript:
                    print(f"Deepgram transcript: {transcript} (is_final: {is_final})")
                    await safe_send_text(json.dumps({
                        "transcript": transcript,
                        "is_final": is_final
                    }))

                    if is_final:
                        session_transcript["text"] += transcript + " "
                        latest_interim["text"] = ""
                    else:
                        latest_interim["text"] = transcript

        except Exception as e:
            print("deepgram_to_browser stopped:", e)

    try:
        await asyncio.gather(
            browser_to_deepgram(),
            deepgram_to_browser()
        )
    finally:
        try:
            await deepgram_ws.close()
        except Exception:
            pass