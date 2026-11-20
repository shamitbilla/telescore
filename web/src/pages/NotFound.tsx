import { Link } from "react-router";

export function NotFound() {
  return (
    <main className="mx-auto max-w-md px-5 py-20 text-center">
      <h1 className="text-3xl font-bold text-brand">Page not found</h1>
      <Link to="/" className="mt-6 inline-block font-semibold text-brand underline underline-offset-4">
        Go to the start
      </Link>
    </main>
  );
}
