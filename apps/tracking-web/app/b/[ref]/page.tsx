import Detail from "./detail";
export default async function Page({
  params,
  searchParams,
}: {
  params: Promise<{ ref: string }>;
  searchParams: Promise<{ service?: string }>;
}) {
  return (
    <Detail
      reference={(await params).ref}
      service={(await searchParams).service}
    />
  );
}
