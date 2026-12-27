import {createRoot} from "react-dom/client";
import {App} from "./App";
import {history} from "./adapter";

createRoot(document.getElementById("root")!).render(<App history={history} />);
