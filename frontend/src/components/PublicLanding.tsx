import { useEffect, useState } from "react";
import { ArrowRight, Box, Building2, Compass, Layers, Lock, MapPin, Scan } from "lucide-react";
import { apiClient } from "../api/client";
import type { JobResponse } from "../types/api";
import { formatShortDate } from "../utils/formatters";

interface PublicLandingProps {
  onOpenAdmin: () => void;
  onPreviewProject?: (job: JobResponse) => void;
}

/**
 * Public landing experience shown on "/" (and any non-/admin route).
 * Keeps creation, file uploads, and system logs strictly behind /admin.
 */
export function PublicLanding({ onOpenAdmin, onPreviewProject }: PublicLandingProps) {
  const [projects, setProjects] = useState<JobResponse[]>([]);
  const [loadingProjects, setLoadingProjects] = useState(true);

  useEffect(() => {
    apiClient
      .listJobs()
      .then((list) => setProjects(list.filter((j) => j.status === "completed" && Boolean(j.model_url))))
      .catch(() => setProjects([]))
      .finally(() => setLoadingProjects(false));
  }, []);

  return (
    <div className="min-h-screen bg-[#F6F7F9] text-slate-900">
      {/* Top Navigation */}
      <header className="sticky top-0 z-20 border-b border-slate-200/80 bg-white/90 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-3.5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-teal-700 text-white">
              <MapPin className="h-4 w-4" />
            </div>
            <span className="text-base font-semibold tracking-tight text-slate-900">
              GeoTwin
            </span>
          </div>

          <nav aria-label="Public navigation" className="hidden items-center gap-7 text-sm font-medium text-slate-600 md:flex">
            <a href="#capabilities" className="hover:text-slate-900 transition">
              Capabilities
            </a>
            <a href="#gallery" className="hover:text-slate-900 transition">
              Published Twins
            </a>
          </nav>

          <button
            type="button"
            onClick={onOpenAdmin}
            className="studio-btn-primary text-xs sm:text-sm"
          >
            <Lock className="h-3.5 w-3.5" />
            Admin Console
          </button>
        </div>
      </header>

      {/* Hero */}
      <section className="mx-auto max-w-6xl px-6 pt-16 pb-14">
        <div className="max-w-3xl">
          <p className="text-xs font-semibold uppercase tracking-wider text-teal-700">
            Automated Spatial Digital Twins
          </p>
          <h1 className="mt-3 text-4xl font-semibold tracking-tight text-slate-900 sm:text-5xl leading-[1.12]">
            Turn maps, site plans, and point clouds into navigable 3D environments.
          </h1>
          <p className="mt-5 text-base leading-relaxed text-slate-600 sm:text-lg">
            GeoTwin converts OpenStreetMap footprints, GeoJSON layers, architectural PDFs,
            and LiDAR or photogrammetry scans into metric-aligned 3D scenes ready for
            orbit inspection and street-level walkthroughs.
          </p>

          <div className="mt-8 flex flex-wrap items-center gap-3">
            <button type="button" onClick={onOpenAdmin} className="studio-btn-primary px-5 py-2.5">
              Open Admin Studio
              <ArrowRight className="h-4 w-4" />
            </button>
            <a href="#gallery" className="studio-btn-secondary px-5 py-2.5">
              Browse Published Twins
            </a>
          </div>
        </div>
      </section>

      {/* Capabilities */}
      <section id="capabilities" className="border-t border-slate-200/80 bg-white py-14">
        <div className="mx-auto max-w-6xl px-6">
          <div className="max-w-xl">
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              Built for real-world geospatial workflows
            </h2>
            <p className="mt-1.5 text-sm text-slate-500">
              Every model is anchored to a metric UTM projection with preserved feature metadata.
            </p>
          </div>

          <div className="mt-8 grid gap-5 md:grid-cols-3">
            <div className="rounded-xl border border-slate-200 bg-[#F9FAFB] p-6">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white border border-slate-200 text-teal-700">
                <Compass className="h-4 w-4" />
              </div>
              <h3 className="mt-4 text-sm font-semibold text-slate-900">
                Location-Based Acquisition
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                Search any address or neighbourhood to fetch building footprints, road networks,
                open spaces, and elevation terrain automatically.
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-[#F9FAFB] p-6">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white border border-slate-200 text-teal-700">
                <Layers className="h-4 w-4" />
              </div>
              <h3 className="mt-4 text-sm font-semibold text-slate-900">
                Site Plans &amp; Custom GIS
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                Combine GeoJSON exports, vector PDFs, and site imagery with georeferencing
                and conflict resolution before 3D extrusion.
              </p>
            </div>

            <div className="rounded-xl border border-slate-200 bg-[#F9FAFB] p-6">
              <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-white border border-slate-200 text-teal-700">
                <Scan className="h-4 w-4" />
              </div>
              <h3 className="mt-4 text-sm font-semibold text-slate-900">
                LiDAR &amp; Photogrammetry
              </h3>
              <p className="mt-1.5 text-sm leading-relaxed text-slate-600">
                Process LAS, LAZ, and PLY point clouds or overlapping photographs into
                reconstructed 3D meshes stored in object storage.
              </p>
            </div>
          </div>
        </div>
      </section>

      {/* Public Showcase */}
      <section id="gallery" className="mx-auto max-w-6xl px-6 py-14">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div>
            <h2 className="text-xl font-semibold tracking-tight text-slate-900">
              Published 3D Digital Twins
            </h2>
            <p className="mt-1 text-sm text-slate-500">
              Completed scenes available for public read-only inspection.
            </p>
          </div>
          <button type="button" onClick={onOpenAdmin} className="studio-btn-secondary text-xs">
            Create or manage in /admin
          </button>
        </div>

        {loadingProjects ? (
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3].map((n) => (
              <div key={n} className="h-36 animate-pulse rounded-xl border border-slate-200 bg-white" />
            ))}
          </div>
        ) : projects.length === 0 ? (
          <div className="mt-6 rounded-xl border border-dashed border-slate-300 bg-white px-6 py-10 text-center">
            <Building2 className="mx-auto h-7 w-7 text-slate-400" />
            <p className="mt-2.5 text-sm font-medium text-slate-900">
              No public 3D twins published yet
            </p>
            <p className="mt-1 text-xs text-slate-500">
              Sign in to the Admin Console at <code className="font-mono text-slate-700">/admin</code> to generate your first digital twin.
            </p>
            <button type="button" onClick={onOpenAdmin} className="mt-4 studio-btn-primary text-xs">
              Sign in to /admin
            </button>
          </div>
        ) : (
          <div className="mt-6 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {projects.map((p) => (
              <div
                key={p.id}
                className="studio-card flex flex-col justify-between p-5 transition hover:border-slate-300"
              >
                <div>
                  <div className="flex items-center justify-between gap-2">
                    <span className="inline-flex items-center gap-1.5 rounded-md bg-teal-50 px-2 py-0.5 text-xs font-medium text-teal-800 border border-teal-200">
                      <Box className="h-3 w-3" />
                      3D Ready
                    </span>
                    <span className="text-xs text-slate-400">
                      {formatShortDate(p.created_at)}
                    </span>
                  </div>
                  <h3 className="mt-3 text-sm font-semibold text-slate-900 truncate">{p.project_name}</h3>
                  <p className="mt-1 text-xs text-slate-500 capitalize">
                    {p.mode.replace("_", " ")}
                  </p>
                </div>

                {onPreviewProject && (
                  <button
                    type="button"
                    onClick={() => onPreviewProject(p)}
                    className="mt-4 studio-btn-secondary w-full text-xs py-1.5"
                  >
                    Inspect 3D Scene
                    <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      <footer className="border-t border-slate-200/80 bg-white py-6">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-6 text-xs text-slate-500">
          <span>&copy; {new Date().getFullYear()} GeoTwin 3D — Spatial Digital Twin Platform</span>
          <span>Public Showcase · Admin workspace at /admin</span>
        </div>
      </footer>
    </div>
  );
}
