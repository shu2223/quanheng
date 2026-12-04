import { Describe } from "./pages/Describe";
import { Editor } from "./pages/Editor";
import { Home } from "./pages/Home";
import { ImportProblem } from "./pages/ImportProblem";
import { NewFromProblem } from "./pages/NewFromProblem";
import { ProblemPage } from "./pages/ProblemPage";
import { Settings } from "./pages/Settings";
import { useRoute, type Route } from "./router";
import { ToastProvider } from "./ui";

function Page(props: { route: Route }) {
  const { route } = props;
  if (route.page === "decision") return <Editor key={route.id} id={route.id} step={route.step} />;
  if (route.page === "problem") {
    return route.view === "new" ? (
      <NewFromProblem key={route.hash} hash={route.hash} />
    ) : (
      <ProblemPage key={route.hash} hash={route.hash} />
    );
  }
  if (route.page === "import") return <ImportProblem />;
  if (route.page === "describe") return <Describe />;
  if (route.page === "settings") return <Settings />;
  return <Home />;
}

export function App() {
  return (
    <ToastProvider>
      <Page route={useRoute()} />
    </ToastProvider>
  );
}
