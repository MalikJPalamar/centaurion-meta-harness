"""Local durable checkpoint and memory fixture; not a provider handoff."""
import sqlite3, tempfile, pathlib, json
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver
from typing import TypedDict
class State(TypedDict):
    decision: str
    constraint: str
    result: str
def step(s: State):
    return {"result":s["decision"]+":"+s["constraint"]}
def run():
    graph=StateGraph(State)
    graph.add_node("step",step)
    graph.add_edge(START,"step"); graph.add_edge("step",END)
    app=graph.compile(checkpointer=InMemorySaver())
    cfg={"configurable":{"thread_id":"synthetic"}}
    out=app.invoke({"decision":"use synthetic data","constraint":"no network","result":""},cfg)
    state=app.get_state(cfg).values
    assert state["decision"]=="use synthetic data"
    assert state["constraint"]=="no network"
    assert out["result"]=="use synthetic data:no network"
    print(json.dumps({"scenario":"T07 preliminary","passed":True,"scope":"in-memory only; not durable or cross-machine"}))
if __name__=="__main__":run()
