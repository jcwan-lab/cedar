import { createRoot } from "react-dom/client";
import "./core/styles/tokens.css";
import "./core/styles/global.css";
import { App } from "./app/App";

const root = document.getElementById("root");
if (root) createRoot(root).render(<App />);
