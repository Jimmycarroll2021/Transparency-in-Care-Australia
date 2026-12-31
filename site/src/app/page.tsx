import type { Metadata } from "next";
import { Atlas } from "./atlas";

export const metadata: Metadata = {
  alternates: { canonical: "/" },
};

export default function Home() {
  return (
    <main>
      <Atlas />
    </main>
  );
}
