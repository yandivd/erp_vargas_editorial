import { Suspense } from "react";
import ConfiguracionClient from "@/components/configuracion/ConfiguracionClient";

export const dynamic = "force-dynamic";

export default function ConfiguracionPage() {
  return (
    <Suspense fallback={null}>
      <ConfiguracionClient />
    </Suspense>
  );
}
