import { Editor } from "./pages/Editor";
import { Home } from "./pages/Home";
import { useRoute } from "./router";
import { ToastProvider } from "./ui";

export function App() {
  const route = useRoute();
  return (
    <ToastProvider>
      {route.page === "home" ? <Home /> : <Editor key={route.id} id={route.id} step={route.step} />}
    </ToastProvider>
  );
}
