import assert from "node:assert/strict";
import { test } from "node:test";
import { callIn, inside, insideWindow, isHere, outside, readAddress, readCall, readLink, samePage } from "../../src/address.js";

test("an address is https, or http on this computer, and only its origin is kept", () => {
  assert.deepEqual(readAddress(" https://pc.example.ts.net/chat?thread=1#x "), { origin: "https://pc.example.ts.net" });
  assert.deepEqual(readAddress("pc.example.ts.net"), { origin: "https://pc.example.ts.net" });
  assert.deepEqual(readAddress("https://pc.example.ts.net:8443"), { origin: "https://pc.example.ts.net:8443" });
  assert.deepEqual(readAddress("localhost:8787"), { origin: "http://localhost:8787" });
  assert.deepEqual(readAddress("127.0.0.1:8787/chat"), { origin: "http://127.0.0.1:8787" });
  assert.deepEqual(readAddress("http://[::1]:8787"), { origin: "http://[::1]:8787" });
  assert.deepEqual(readAddress("HTTP://LOCALHOST:8787"), { origin: "http://localhost:8787" });
});

test("what is not an address says why", () => {
  for (const [typed, why] of [
    ["", "empty"], ["   ", "empty"], [null, "empty"], [undefined, "empty"],
    ["http://192.168.1.20:8787", "http"], ["http://pc.example.ts.net", "http"],
    ["http://127.0.0.1.example.com", "http"], ["http://localhost.example.com", "http"],
    ["https://me:secret@pc.example.ts.net", "bad"], ["file:///C:/Windows", "bad"], ["ftp://pc", "bad"],
    ["javascript:alert(1)", "bad"], ["huo-app://shell", "bad"], ["https://", "bad"], ["https://a b", "bad"],
    [`https://${"a".repeat(3000)}`, "bad"],
  ]) assert.deepEqual(readAddress(typed), { why }, String(typed).slice(0, 40));
});

test("only this computer can have its Huo started", () => {
  assert.ok(isHere("http://127.0.0.1:8787") && isHere("http://localhost:1") && isHere("http://[::1]:8787"));
  assert.ok(!isHere("https://pc.example.ts.net") && !isHere("https://127.0.0.1.example.com") && !isHere(""));
});

test("a link is a page of Huo and never another host", () => {
  assert.equal(readLink("/chat?thread=ab12#m3"), "/chat?thread=ab12#m3");
  assert.equal(readLink("/"), "/");
  for (const bad of ["", "chat", "//evil.example", "/\\evil.example", "/..//evil.example", "https://evil.example", "/a\nb", "/a\\b", null, 7, `/${"a".repeat(3000)}`]) {
    assert.equal(readLink(bad), "", JSON.stringify(bad)?.slice(0, 40));
  }
});

test("the same page is the same wherever he is in it", () => {
  assert.ok(samePage("/chat?thread=1#m9", "/chat?thread=1"));
  assert.ok(!samePage("/chat?thread=1", "/chat?thread=2"));
  assert.ok(!samePage("", ""));
  assert.ok(!samePage("//evil", "//evil"));
});

test("inside is the origin, to the letter", () => {
  const huo = "http://127.0.0.1:8787";
  assert.ok(inside("http://127.0.0.1:8787/chat", huo));
  for (const url of ["http://localhost:8787/", "http://127.0.0.1:87870/", "https://127.0.0.1:8787/", "http://127.0.0.1:8787@evil.example/", "file:///x", "about:blank", "blob:http://127.0.0.1:8787/1"]) {
    assert.ok(!inside(url, huo), url);
  }
  assert.ok(insideWindow("blob:http://127.0.0.1:8787/1", huo));
  assert.ok(!insideWindow("blob:https://evil.example/1", huo));
  assert.ok(!insideWindow("about:blank", huo));
});

test("the system gets web pages and mail, nothing that runs", () => {
  assert.equal(outside("https://example.com/a"), "https://example.com/a");
  assert.equal(outside("mailto:me@example.com"), "mailto:me@example.com");
  for (const url of ["file:///C:/Windows/System32/calc.exe", "ms-settings:", "javascript:alert(1)", "huo://open", "data:text/html,x", "about:blank", "", null]) assert.equal(outside(url), "", String(url));
});

test("huo:// opens a page, and says when the address is another", () => {
  const now = "http://127.0.0.1:8787";
  const pair = "huo://open?address=https%3A%2F%2Fpc.example.ts.net&path=%2Fpair%23abc";
  assert.deepEqual(readCall(pair, now), { address: "https://pc.example.ts.net", link: "/pair#abc", known: false });
  assert.deepEqual(readCall(pair, "https://pc.example.ts.net"), { address: "https://pc.example.ts.net", link: "/pair#abc", known: true });
  assert.deepEqual(readCall("huo://open?path=%2Fchat", now), { address: now, link: "/chat", known: true });
  assert.deepEqual(readCall("huo://open/?address=http%3A%2F%2F127.0.0.1%3A8787", now), { address: now, link: "/chat", known: true });
  for (const bad of [
    "huo://quit", "https://open?path=/", "huo://open?path=%2F%2Fevil.example", "huo://open?path=https%3A%2F%2Fevil.example",
    "huo://open?address=http%3A%2F%2Fevil.example&path=%2F", "huo://open?address=javascript%3Aalert(1)", "", null,
  ]) assert.equal(readCall(bad, now), null, String(bad));
  assert.equal(callIn(["Huo.exe", "--hidden", pair]), pair);
  assert.equal(callIn(["Huo.exe", "C:\\huo"]), "");
});
