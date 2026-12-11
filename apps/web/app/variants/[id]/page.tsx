"use client";
import { PageHeader, ButtonLink } from "@/components/ui";
import { VariantDetailView } from "@/components/variant";
import { useParams } from "@/lib/nav";

export default function VariantPage() {
  const { id } = useParams() as { id: string };
  return (
    <>
      <PageHeader title="Variant detail" actions={<ButtonLink href="/variants">Back to variants</ButtonLink>} />
      <VariantDetailView id={id} />
    </>
  );
}
