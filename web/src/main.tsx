import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App.tsx";
import { AssistantEval } from "./ui/AssistantEval.tsx";

createRoot(document.getElementById("root")!).render(
  <StrictMode>{window.location.hash === "#assistant-eval" ? <AssistantEval /> : <App />}</StrictMode>,
);
