from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Literal
from datetime import datetime, timedelta
import uvicorn

from sentence_transformers import SentenceTransformer
import chromadb
from chromadb.config import Settings

# ================== FastAPI setup ==================

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ================== NLP + Vector DB ==================

# Lightweight sentence embedding model for semantic recall. 
embedder = SentenceTransformer("all-MiniLM-L6-v2")

# Local persistent Chroma DB for memories. 
client = chromadb.PersistentClient(
    path="chroma_data",
    settings=Settings()
)

collection = client.get_or_create_collection(name="chat_memories")


# ================== Data models ==================

class ChatRequest(BaseModel):
    user_id: str
    message: str

class MemoryItem(BaseModel):
    id: str
    user_id: str
    text: str
    importance: Literal["low", "medium", "high"]
    created_at: datetime
    expires_at: datetime | None = None

class ChatResponse(BaseModel):
    reply: str
    memories: List[MemoryItem]
    forgotten_ids: List[str]
    retrieved_context: List[str]

class ModeRequest(BaseModel):
    mode: Literal["normal", "forgetful", "anxious", "archivist"]


CURRENT_MODE: str = "normal"


# ================== Importance + expiry ==================

def compute_importance(message: str) -> str:
    text = message.lower().strip()
    score = 0

    # Length
    if len(text) > 120:
        score += 3
    elif len(text) > 60:
        score += 2
    elif len(text) > 20:
        score += 1

    # Personal facts
    if "my name is" in text:
        score += 5
    if any(k in text for k in ["i live in", "i am from", "my birthday is", "my dob is"]):
        score += 4

    # Tasks, exams, deadlines, goals
    if any(k in text for k in ["exam", "test", "assignment", "submission", "deadline", "project"]):
        score += 4
    if any(k in text for k in ["my goal is", "i want to", "i have to", "i need to", "my target is"]):
        score += 3

    # Feelings
    if any(k in text for k in ["i am sad", "i'm sad", "feeling sad", "depressed", "stressed", "very stressed", "anxious"]):
        score += 3
    if any(k in text for k in ["i am happy", "i'm happy", "feeling great", "excited", "proud"]):
        score += 2

    # Explicit remember
    if "remember this" in text or "yaad rakhna" in text:
        score += 4

    # Small talk penalty
    if text in ["hi", "hello", "hey", "hi!", "hello!", "hey!"]:
        score -= 2
    if "how are you" in text and len(text) < 30:
        score -= 1

    if score >= 5:
        return "high"
    if score >= 3:
        return "medium"
    return "low"


def get_expiry(importance: str) -> datetime | None:
    now = datetime.utcnow()

    if CURRENT_MODE == "anxious":
        if importance == "high":
            return now + timedelta(minutes=60)
        if importance == "medium":
            return now + timedelta(minutes=30)
        return now + timedelta(minutes=10)

    if CURRENT_MODE == "forgetful":
        if importance == "high":
            return now + timedelta(minutes=10)
        if importance == "medium":
            return now + timedelta(minutes=5)
        return now + timedelta(minutes=1)

    if CURRENT_MODE == "archivist":
        if importance == "high":
            return now + timedelta(hours=2)
        if importance == "medium":
            return now + timedelta(minutes=30)
        return now + timedelta(minutes=5)

    # normal
    if importance == "high":
        return now + timedelta(minutes=30)
    if importance == "medium":
        return now + timedelta(minutes=12)
    return now + timedelta(minutes=3)


# ================== Vector DB helpers ==================

def add_memory_vector(
    mem_id: str,
    user_id: str,
    text: str,
    importance: str,
    created_at: datetime,
    expires_at: datetime | None
):
    emb = embedder.encode([text])[0].tolist()
    metadata = {
        "user_id": user_id,
        "importance": importance,
        "created_at": created_at.isoformat(),
        "expires_at": expires_at.isoformat() if expires_at else "",
        "text": text,
    }
    collection.add(
        ids=[mem_id],
        embeddings=[emb],
        documents=[text],
        metadatas=[metadata],
    )


def get_user_memories(user_id: str) -> List[MemoryItem]:
    results = collection.get(
        where={"user_id": user_id},
        include=["metadatas", "documents"],
    )
    items: List[MemoryItem] = []
    for i, mid in enumerate(results["ids"]):
        meta = results["metadatas"][i]
        text = results["documents"][i]
        created_at = datetime.fromisoformat(meta["created_at"])
        expires_str = meta.get("expires_at", "") or ""
        expires_at = datetime.fromisoformat(expires_str) if expires_str else None
        items.append(
            MemoryItem(
                id=mid,
                user_id=meta["user_id"],
                text=text,
                importance=meta["importance"],
                created_at=created_at,
                expires_at=expires_at,
            )
        )
    return items


def delete_memory_by_id(mem_id: str):
    collection.delete(ids=[mem_id])


def forget_expired_for_user(user_id: str) -> List[str]:
    now = datetime.utcnow()
    items = get_user_memories(user_id)
    forgotten_ids: List[str] = []
    for m in items:
        if m.expires_at and m.expires_at < now:
            delete_memory_by_id(m.id)
            forgotten_ids.append(m.id)
    return forgotten_ids


def semantic_recall(user_id: str, message: str, k: int = 3) -> List[str]:
    if message.strip() == "":
        return []
    try:
        emb = embedder.encode([message])[0].tolist()
        res = collection.query(
            query_embeddings=[emb],
            n_results=k,
            where={"user_id": user_id},
            include=["documents", "metadatas", "distances"],
        )
        docs = res["documents"][0] if res["documents"] else []
        return docs
    except Exception:
        return []


# ================== Bot reply logic ==================

def bot_reply(message: str, user_id: str, context_memories: List[str]) -> str:
    text = message.lower().strip()

    # ----- greetings & intro -----
    if any(g in text for g in ["hi", "hello", "hey"]) and len(text) <= 15:
        return (
            "Hi! I'm your selective‑amnesia bot. Main sirf important cheezein yaad rakhta hoon, "
            "baaki dheere‑dheere bhool jata hoon. Batao, kya yaad rakhna hai?"
        )

    if "how are you" in text:
        return "I'm good, bas memories manage kar raha hoon. Tum kaise ho, stressed ya chill?"
        # ----- simple yes / ok acknowledgements -----
    if text in ["ha", "haa", "yes", "yeah", "ok", "okay", "thik hai", "theek hai"]:
        return "Theek hai, note kar liya. Agar kuch important yaad rakhwana ho to seedha likho, jaise: 'My exam is on 26 Dec'."


    # ----- name handling -----
    if "my name is" in text:
        name = message.split("my name is")[-1].strip(" .!?,")
        if not name:
            name = "there"
        return f"Nice to meet you, {name}! Ab main try karunga tumhara naam zyada time tak yaad rakhne ka."

    if "what is my name" in text or "do you know my name" in text:
        mems = get_user_memories(user_id)
        name_mems = [m for m in mems if "my name is" in m.text.lower()]
        if name_mems:
            last = name_mems[-1].text.split("my name is")[-1].strip(" .!?,")
            return (
                f"Tumne mujhe bataya tha ki tumhara naam {last} hai. "
                "Agar galat hai to phir se bolo: 'My name is ...'."
            )
        return "Abhi mujhe tumhara naam yaad nahi. Simple se bolo: 'My name is Tanmay'."

    # ----- feelings / mood -----
    if any(w in text for w in ["i am sad", "i'm sad", "feeling sad", "depressed"]):
        return (
            "Ye sun ke bura laga. Agar tum chaho to thoda detail me bata sakte ho, "
            "main is feeling ko high‑priority memory banaunga."
        )

    if any(w in text for w in ["i am happy", "i'm happy", "feeling great", "excited"]):
        return (
            "Nice! Ye positive moment main yaad rakhna chahunga. "
            "Batao, kis wajah se tum itne happy ho?"
        )

    if "stressed" in text or "very stressed" in text or "anxious" in text:
        exam_related = semantic_recall(user_id, "exam", k=1)
        if exam_related:
            return (
                "Lagta hai tum stressed ho aur pehle exam/assignment ka zikr kiya tha. "
                "Chalo ek kaam karo: 2–3 chhote tasks likho jo aaj complete kar sakte ho. "
                "Main tumhari stress wali baat ko bhi kuch time tak yaad rakhunga."
            )
        return (
            "Stressed feel karna normal hai, especially jab kaafi kaam pending ho. "
            "Kaunsa kaam ya situation tumhe sabse zyada pressure de raha hai?"
        )
    
        # ----- exam date recall -----
    if "when is my exam" in text or "what is my exam date" in text or "mera exam kab" in text or "kab hai mera exam" in text:
        mems = get_user_memories(user_id)
        exam_mems = [
            m for m in mems
            if "exam" in m.text.lower() and ("my exam" in m.text.lower() or "exam is" in m.text.lower())
        ]
        if not exam_mems:
            return "Mujhe tumhara exam date yaad nahi aa raha. Ek baar phir se clear likho: 'My exam is on 26 Dec'."
        latest = sorted(exam_mems, key=lambda x: x.created_at)[-1]
        return f"Tumne mujhe pehle bataya tha: '{latest.text}'."


    # ----- exams / study / deadlines -----
    if any(w in text for w in ["exam", "test", "assignment", "submission", "deadline"]):
        # Agar exam ke sath date / today / month type info bhi hai
        if any(p in text for p in ["today", "tomorrow", "on ", "is on", "is at", " jan", " feb", " mar", " apr", " may", " jun", " jul", " aug", " sep", " oct", " nov", " dec", " dec "]):
            return (
                "Got it, tumne mujhe apne exam/assignment ki date bata di. "
                "Main ise important memory ki tarah store kar raha hoon, "
                "taaki baad me tum puch sako: 'What do you remember about my exam?'."
            )
        return (
            "Exams aur deadlines heavy lag sakte hain, par manageable hote hain. "
            "Exact date aur subject clear bata do, main use important memory ki tarah rakhunga."
        )

    # ----- goals / plans -----
    if any(w in text for w in ["my goal is", "my target is"]):
        return (
            "Yeh strong goal hai. Main isse high‑importance memory ki tarah store karunga, "
            "taaki baad me tum dekh sako ki tum kya achieve karna chahte the."
        )

    if "remind me" in text or "remember this" in text or "yaad rakhna" in text:
        return (
            "Theek hai, main is baat ko thoda zyada time ke liye yaad rakhne ki koshish karunga. "
            "Baad me puchna: 'What do you remember about me?'."
        )

    # ----- memory introspection -----
    if "what did i tell you to remember" in text:
        mems = get_user_memories(user_id)
        if not mems:
            return "Abhi tak tumne mujhe koi khaas cheez yaad rakhne ko nahi bola, ya sab expire ho chuki hai."
        last = [m.text for m in sorted(mems, key=lambda x: x.created_at)][-5:]
        joined = "; ".join(last)
        return f"Recently tumne mujhe ye points yaad rakhne ko bole the: {joined}."

    if "what do you remember about me" in text or "what do you remember" in text:
        mems = get_user_memories(user_id)
        if not mems:
            return "Abhi mere paas tumhare baare me koi active memory nahi hai."
        important = [m.text for m in mems if m.importance != "low"]
        if not important:
            important = [m.text for m in mems]
        joined = "; ".join(important[:5])
        return f"Mujhe tumhare baare me filhaal ye cheezein yaad hain: {joined}."

    if "what did you forget" in text:
        return (
            "Main low‑importance aur purani baatein automatically delete kar deta hoon, "
            "taaki tumhari privacy safe rahe aur mera brain halka rahe."
        )

    if "why did you forget" in text:
        return (
            "Main teen cheezein dekh ke decide karta hoon: importance score, kitna purana message hai, "
            "aur current mode (normal, forgetful, anxious, archivist)."
        )

    if "mode" in text:
        return (
            f"Abhi mera memory mode '{CURRENT_MODE}' hai. "
            "UI ke dropdown se tum ise normal / forgetful / anxious / archivist me change kar sakte ho."
        )

    # ----- semantic context‑based generic reply -----
    if context_memories:
        joined = "; ".join(context_memories[:2])
        return (
            f"Samjha. Tumne abhi kaha: \"{message}\". "
            f"Pehle tumne iske related ye bataya tha: {joined}. "
            "Kya main in dono ko important samajh kar yaad rakhu?"
        )

    # ----- default fallbacks -----
    if text.endswith("?"):
        return (
            "Achha question hai. Main full‑knowledge wala answer nahi de sakta, "
            "lekin jo tum keh rahe ho use main memory me rakh raha hoon, "
            "taaki baad me context ke saath baat kar sakein."
        )

    return (
        "Theek hai, maine is baat ko thode time ke liye store kar liya hai. "
        "Agar yeh really important hai to usse clear sentence me likho, "
        "jaise: 'My exam is on 20 Dec' ya 'My goal is to finish this project'."
    )
   


# ================== API endpoints ==================

@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest):
    retrieved_docs = semantic_recall(req.user_id, req.message, k=3)
    forgotten_ids = forget_expired_for_user(req.user_id)

    importance = compute_importance(req.message)
    expires_at = get_expiry(importance)
    created_at = datetime.utcnow()

    mem_id = f"{req.user_id}-{int(created_at.timestamp()*1000)}"
    add_memory_vector(mem_id, req.user_id, req.message, importance, created_at, expires_at)

    reply_text = bot_reply(req.message, req.user_id, retrieved_docs)
    memories = get_user_memories(req.user_id)

    return ChatResponse(
        reply=reply_text,
        memories=memories,
        forgotten_ids=forgotten_ids,
        retrieved_context=retrieved_docs,
    )


@app.get("/memories/{user_id}", response_model=List[MemoryItem])
def get_memories(user_id: str):
    forget_expired_for_user(user_id)
    return get_user_memories(user_id)


@app.delete("/memories/{memory_id}")
def delete_memory(memory_id: str):
    delete_memory_by_id(memory_id)
    return {"status": "ok"}


@app.post("/mode")
def set_mode(req: ModeRequest):
    global CURRENT_MODE
    CURRENT_MODE = req.mode
    return {"mode": CURRENT_MODE}


@app.get("/mode")
def get_mode():
    return {"mode": CURRENT_MODE}


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=8000, reload=True)
