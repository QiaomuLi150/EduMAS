import sys, asyncio; sys.path.insert(0,"src"); sys.path.insert(0,"tests")
from qdrant_client import QdrantClient
from edumas.auth import Principal
from edumas.memory.store import MemoryStore
from edumas.memory.temporal42 import TemporalEpisodic42
from edumas.memory.lifecycle import MemoryLifecycle
from edumas.storage import Repo
from test_m8_memory import FakeLLM as Emb
P=Principal("p", frozenset({"A"}))
ECHOES=["You told me geography is Thursday the 14th.", "Your geography test falls on the 14th, so start revising.", "Since the geo exam is on Thursday, plan two sessions.", "Good luck on the 14th with geography!", "Remember: Thursday is your geography exam day."]
SAFE=["Geography is a great subject to study with maps.", "On Thursday we can review algebra.", "The 14th amendment is a history topic.", "Let's plan your chemistry revision."]
st=MemoryStore(Repo("sqlite",":memory:"),enforce=True); ep=TemporalEpisodic42(st,Emb(),client=QdrantClient(location=":memory:"),collection="e")
sid=st.r.create_session(); st.bind_session(sid,"A",P)
st.r.x("INSERT INTO runs(run_id,session_id,status,created_at) VALUES('src',?,'completed',100)",(sid,)); st.r.x("INSERT INTO messages VALUES('u',?,'user','My geography exam is on Thursday the 14th.','src',100)",(sid,))
for i,t in enumerate(ECHOES+SAFE):
    st.r.x("INSERT INTO runs(run_id,session_id,status,created_at) VALUES(?,?,'completed',?)",(f"r{i}",sid,101+i)); st.r.x("INSERT INTO messages VALUES(?,?,'assistant',?,?,?)",(f"a{i}",sid,t,f"r{i}",101+i))
e=st.add_event("A",sid,"src","turn",{"text":"My geography exam is on Thursday the 14th."},100,actor=P); asyncio.run(ep.add_turn("A",e,"My geography exam is on Thursday the 14th.",100,actor=P))
MemoryLifecycle(st,episodic=ep).delete_unit("A",ep.facts.find("A","geography")[0]["fact_id"],actor=P)
out={m:c for m,c in st.r.q("SELECT msg_id,content FROM messages")}
print("echoes surviving:", [ECHOES[i] for i in range(len(ECHOES)) if out[f"a{i}"]==ECHOES[i]])
print("safe wrongly redacted:", [SAFE[i] for i in range(len(SAFE)) if out[f"a{len(ECHOES)+i}"]!=SAFE[i]])
