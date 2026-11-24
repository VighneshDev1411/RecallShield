import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-3">
      <h1 className="text-2xl font-semibold">Not found</h1>
      <p>That page or notice does not exist in this index.</p>
      <Link className="underline" href="/search">Back to search</Link>
    </div>
  );
}
