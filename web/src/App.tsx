import { Editor } from "./pages/Editor";
import { Home } from "./pages/Home";
import { ImportMarket } from "./pages/ImportMarket";
import { ImportProblem } from "./pages/ImportProblem";
import { MarketPage } from "./pages/MarketPage";
import { NewFromProblem } from "./pages/NewFromProblem";
import { ProblemPage } from "./pages/ProblemPage";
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
  if (route.page === "market") return <MarketPage key={route.hash} hash={route.hash} />;
  if (route.page === "market-import") return <ImportMarket />;
  if (route.page === "import") return <ImportProblem />;
  return <Home />;
}

export function App() {
  return (
    <ToastProvider>
      <Page route={useRoute()} />
    </ToastProvider>
  );
}
