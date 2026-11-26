import { Link } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { ConsoleBrand, TopBar, useDocumentTitle } from "@/components/chrome";

export default function NotFound() {
  useDocumentTitle("Page not found");
  return (
    <div className="min-h-dvh">
      <TopBar left={<ConsoleBrand />} />
      <main className="mx-auto grid max-w-md place-items-center px-4 py-24 text-center">
        <p className="text-sm font-medium text-muted-foreground">404</p>
        <h1 className="mt-2 text-2xl font-semibold tracking-tight">This page doesn&apos;t exist</h1>
        <p className="mt-2 text-sm text-muted-foreground">Check the link, or go back to the interview list.</p>
        <Button asChild className="mt-6">
          <Link to="/">Go to interviews</Link>
        </Button>
      </main>
    </div>
  );
}
