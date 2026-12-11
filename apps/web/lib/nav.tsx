"use client";
// Single seam to Next.js routing so components stay framework-agnostic (and testable outside Next).
import NextLink from "next/link";
export { useRouter, usePathname, useSearchParams, useParams } from "next/navigation";
export const Link = NextLink;
