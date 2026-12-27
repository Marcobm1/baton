import test from "node:test";
import assert from "node:assert/strict";
import {history, messages, Missing, rows} from "../src/adapter.ts";

test("map only the fields displayed in the pilot", () => {
  const thread = {id:"a", title:"  Notes ", agent:"gemini", model:"Neon", folder_label:"Atlas", msg_count:1,
    session_id:"internal", folder_key:"private", unrelated:"omit"};
  assert.deepEqual(rows({threads:[thread]}),[
    {id:"a",title:"Notes",project:"Atlas",agent:"gemini",model:"Neon",count:1}
  ]);
  assert.deepEqual(messages("a",{id:"a",messages:[{id:1,role:"user",content:"<b>hi</b>",reasoning:"omit"}]}),
    [{id:1,role:"user",text:"<b>hi</b>"}]);
  assert.deepEqual(messages("a",{id:"a",messages:[]}),[]);
  assert.deepEqual(rows({threads:[]}),[]);
});

test("reject malformed, ambiguous or crossed data", () => {
  for (const id of ["../agents", "a?archive", "x/y", "x#2", "", null]) {
    assert.throws(() => rows({threads:[{id}]}));
  }
  assert.throws(() => rows({threads:[{id:"a"},{id:"a"}]}));
  assert.throws(() => messages("a",{id:"b",messages:[]}));
  assert.throws(() => messages("a",{id:"a",messages:[{id:1,role:"user"}]}));
  assert.throws(() => messages("a",{id:"a",messages:[{id:1,role:"system",content:"hello"}]}));
});

test("the API has exactly two reads and does not follow redirects", async t => {
  const signal = new AbortController().signal;
  const calls = [];
  t.mock.method(globalThis,"fetch", async (path,options) => {
    calls.push(path);
    assert.equal(options.signal,signal);
    assert.equal(options.redirect,"error");
    assert.equal(options.mode,"same-origin");
    assert.equal(options.method ?? "GET","GET");
    assert.equal(options.cache,"no-store");
    return path.endsWith("threads") ? Response.json({threads:[]}) : new Response(null,{status:404});
  });
  await history.list(signal);
  await assert.rejects(() => history.read("missing",signal),Missing);
  await assert.rejects(() => history.read("../admin",signal));
  assert.deepEqual(calls,["/api/chat-threads","/api/chat-threads/missing"]);
});
