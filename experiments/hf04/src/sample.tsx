// Static sample entry. Never embed profile data or an API in the downloadable preview.
import {createRoot} from "react-dom/client";
import {App} from "./App";
import {rows,messages, type History} from "./adapter";

const texts = [
  ["How should we check the conversation list?", "Resize the sidebar without moving the active conversation."],
  ["Can we put a project name next to the conversation?", "Keep the project label and shorten only the conversation title."],
  ["What if another answer arrives while I am reading?", "Keep the current paragraph in view. Offer a shortcut to the latest message."],
  ["What should happen to my draft?", "Switch conversations and check that the unsent text stays with its author."],
  ["How do I check the focus ring?", "Use Tab to reach Details. Open with Enter and return to the conversation."],
  ["What do we need on a small screen?", "Show details as a sheet, leaving more room for the conversation. Escape should close the sheet."],
  ["Which colours work best here?", "Start with a neutral surface. Use a stronger colour for keyboard focus, and make the Huo palette optional."],
  ["How do we know the pilot is safe to try?", "The sample uses fictional conversations. Drafts stay in this tab, and there is no action to send a message."],
];
const samples = [
  {id:"pilot-a",title:"Layout and keyboard navigation",agent:"codex",model:"Astra",text:texts.flat()},
  {id:"pilot-b",title:"Release notes",agent:"claude-code",model:"Opus",text:[
    "What should the release notes highlight?",
    "Readers can switch conversations without losing their place or an unsent draft.",
  ]},
  {id:"pilot-empty",title:"New conversation",agent:"gemini",model:"Neon",text:[]},
];
const demo: History = {
  async list() {
    return rows({threads:samples.map(thread => ({...thread,folder_label:"Atlas",msg_count:thread.text.length}))});
  },
  async read(id) {
    const item = samples.find(sample => sample.id === id);
    if (!item) throw new Error("Missing sample");
    return messages(id,{id,messages:item.text.map((content,i) => ({id:i+1,role:i%2 ? "assistant":"user",content}))});
  },
};
createRoot(document.getElementById("root")!).render(<App history={demo} sample/>);
