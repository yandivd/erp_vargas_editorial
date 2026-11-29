import Skeleton from "@/components/ui/Skeleton";

export default function DistribucionUtilidadesLoading() {
  return (
    <div className="mx-auto max-w-7xl" role="status" aria-label="Cargando distribución de utilidades">
      <div className="mb-6">
        <Skeleton className="mb-2 h-8 w-72" />
        <Skeleton className="h-4 w-96" />
      </div>
      <div className="mb-4 grid gap-3 md:grid-cols-3">
        {Array.from({ length: 3 }, (_, index) => (
          <div key={index} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-28" />
            <Skeleton className="mb-3 h-7 w-32" />
            <Skeleton className="h-3 w-40" />
          </div>
        ))}
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {Array.from({ length: 4 }, (_, index) => (
          <div key={index} className="rounded-xl border border-line bg-white p-5">
            <Skeleton className="mb-3 h-3 w-36" />
            <Skeleton className="h-6 w-28" />
          </div>
        ))}
      </div>
    </div>
  );
}
