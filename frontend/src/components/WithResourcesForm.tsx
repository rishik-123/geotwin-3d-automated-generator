/**
 * Mode A (With Resources) workflow: drag-and-drop GeoJSON/PDF/image upload, georeferencing, conflict review, and 3D generation.
 */
import { useState, type ChangeEvent, type DragEvent } from "react";
import {
  AlertTriangle,
  Box,
  CheckCircle2,
  FileCheck2,
  FileText,
  Image as ImageIcon,
  Loader2,
  MapPin,
  Upload,
} from "lucide-react";
import { apiClient } from "../api/client";
import type {
  ConflictResolution,
  JobResponse,
  ResourceSessionResponse,
} from "../types/api";

interface Props {
  onJobStarted: (job: JobResponse) => void;
}

const ALLOWED_EXTS = [".geojson", ".json", ".pdf", ".jpg", ".jpeg", ".png"];

export function WithResourcesForm({ onJobStarted }: Props) {
  const [projectName, setProjectName] = useState("");
  const [session, setSession] = useState<ResourceSessionResponse | null>(null);
  const [uploading, setUploading] = useState(false);
  const [processing, setProcessing] = useState(false);
  const [integrating, setIntegrating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragOver, setDragOver] = useState(false);

  const [pdfPages, setPdfPages] = useState<Record<string, number[]>>({});
  const [targetBbox, setTargetBbox] = useState<[number, number, number, number]>([72.832, 18.931, 72.835, 18.934]);
  const [resolutions, setResolutions] = useState<Record<string, ConflictResolution>>({});
  const [adminConfirmed, setAdminConfirmed] = useState(false);

  const handleFiles = async (fileList: FileList | File[]) => {
    const files = Array.from(fileList);
    if (files.length === 0) return;

    const invalid = files.filter(
      (f) => !ALLOWED_EXTS.some((ext) => f.name.toLowerCase().endsWith(ext))
    );
    if (invalid.length > 0) {
      setError(`Unsupported file(s): ${invalid.map((f) => f.name).join(", ")}. Allowed: ${ALLOWED_EXTS.join(", ")}`);
      return;
    }

    setError(null);
    setUploading(true);
    try {
      let curSession = session;
      if (!curSession) {
        const name = projectName.trim().length >= 2 ? projectName.trim() : "Resource Digital Twin";
        curSession = await apiClient.createResourceSession(name);
      }
      const uploaded = await apiClient.uploadSessionFiles(curSession.id, files);
      setSession({
        ...curSession,
        resources: [...curSession.resources, ...uploaded],
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resource upload failed");
    } finally {
      setUploading(false);
    }
  };

  const handleDrop = async (e: DragEvent<HTMLDivElement>) => {
    e.preventDefault();
    setDragOver(false);
    if (e.dataTransfer.files) {
      await handleFiles(e.dataTransfer.files);
    }
  };

  const handleFileInput = async (e: ChangeEvent<HTMLInputElement>) => {
    if (e.target.files) {
      await handleFiles(e.target.files);
    }
  };

  const handleProcess = async () => {
    if (!session) return;
    setProcessing(true);
    setError(null);
    try {
      const updated = await apiClient.processResourceSession(session.id, pdfPages);
      setSession(updated);
      setAdminConfirmed(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Resource processing failed");
    } finally {
      setProcessing(false);
    }
  };

  const handleGeoreference = async () => {
    if (!session) return;
    setProcessing(true);
    setError(null);
    try {
      const updated = await apiClient.georeferenceResourceSession(session.id, targetBbox);
      setSession(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Georeferencing failed");
    } finally {
      setProcessing(false);
    }
  };

  const handleIntegrateAndGenerate = async () => {
    if (!session || !adminConfirmed) return;
    setIntegrating(true);
    setError(null);
    try {
      const integrated = await apiClient.integrateResourceSession(session.id, true, resolutions);
      setSession(integrated);
      const genJob = await apiClient.generate3DFromSession(integrated.id);
      onJobStarted(genJob);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Integration / 3D generation failed");
    } finally {
      setIntegrating(false);
    }
  };

  const hasResources = Boolean(session && session.resources.length > 0);
  const hasPdf = Boolean(session?.resources.some((r) => r.resource_type === "pdf"));

  return (
    <div className="space-y-5">
      <div>
        <label htmlFor="wr-project-name" className="block text-sm font-medium text-slate-300 mb-1.5">
          Project Name
        </label>
        <input
          id="wr-project-name"
          type="text"
          value={projectName}
          onChange={(e) => setProjectName(e.target.value)}
          placeholder="e.g., Campus Site Plan Twin"
          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
        />
      </div>

      {/* Drag & Drop Multi-File Upload */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragOver(true);
        }}
        onDragLeave={() => setDragOver(false)}
        onDrop={handleDrop}
        className={`rounded-xl border-2 border-dashed p-6 text-center transition ${
          dragOver ? "border-cyan-400 bg-cyan-500/10" : "border-slate-700 bg-slate-900/50"
        }`}
      >
        <Upload className="mx-auto h-7 w-7 text-cyan-400 mb-2" />
        <p className="text-sm font-medium text-slate-200">
          Drag & drop GeoJSON, Site Plan PDFs, and Reference Images here
        </p>
        <p className="mt-1 text-xs text-slate-400">
          Supported: <code>.geojson</code>, <code>.json</code>, <code>.pdf</code>, <code>.jpg</code>, <code>.jpeg</code>,{" "}
          <code>.png</code>
        </p>
        <label className="mt-3 inline-flex cursor-pointer items-center gap-2 rounded-lg bg-slate-800 px-4 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700">
          {uploading ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Upload className="h-3.5 w-3.5" />}
          <span>{uploading ? "Uploading..." : "Browse Files"}</span>
          <input
            type="file"
            multiple
            accept=".geojson,.json,.pdf,.jpg,.jpeg,.png"
            onChange={handleFileInput}
            className="hidden"
          />
        </label>
      </div>

      {error && (
        <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Uploaded Resource List */}
      {hasResources && session && (
        <div className="space-y-3 rounded-xl border border-slate-800 bg-slate-900/60 p-4">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">
              Uploaded Resources ({session.resources.length})
            </h3>
            <button
              type="button"
              onClick={handleProcess}
              disabled={processing}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
            >
              {processing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileCheck2 className="h-3.5 w-3.5" />}
              {processing ? "Processing..." : "Process Resources"}
            </button>
          </div>

          <div className="space-y-2">
            {session.resources.map((res) => (
              <div
                key={res.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
              >
                <div className="flex items-center gap-2">
                  {res.resource_type === "pdf" ? (
                    <FileText className="h-4 w-4 text-amber-400" />
                  ) : res.resource_type === "image" ? (
                    <ImageIcon className="h-4 w-4 text-emerald-400" />
                  ) : (
                    <MapPin className="h-4 w-4 text-cyan-400" />
                  )}
                  <span className="font-medium text-slate-100">{res.filename}</span>
                  <span className="text-slate-500">
                    ({res.resource_type.toUpperCase()}, {(res.size_bytes / 1024).toFixed(1)} KB, {res.storage_backend})
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {res.resource_type === "pdf" && res.page_count && res.page_count > 1 && (
                    <label className="flex items-center gap-1 text-[11px] text-slate-400">
                      Page:
                      <select
                        value={(pdfPages[res.id] || res.selected_pages || [1])[0]}
                        onChange={(e) => setPdfPages({ ...pdfPages, [res.id]: [Number(e.target.value)] })}
                        className="rounded border border-slate-700 bg-slate-900 px-1.5 py-0.5 text-slate-200"
                      >
                        {Array.from({ length: res.page_count }, (_, i) => i + 1).map((p) => (
                          <option key={p} value={p}>
                            {p} / {res.page_count}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <span
                    className={`rounded px-2 py-0.5 text-[11px] uppercase ${
                      res.status === "processed"
                        ? "bg-emerald-500/15 text-emerald-300"
                        : res.status === "failed"
                        ? "bg-rose-500/15 text-rose-300"
                        : "bg-slate-800 text-slate-300"
                    }`}
                  >
                    {res.status}
                  </span>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Extraction Preview & Georeferencing */}
      {session?.report && (
        <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-xs">
          <h3 className="text-sm font-semibold text-slate-100">Extraction & Quality Summary</h3>
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <span className="text-slate-400">GeoJSON Features</span>
              <p className="mt-1 text-base font-semibold text-cyan-300">
                {session.report.features_by_source.geojson ?? 0}
              </p>
            </div>
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <span className="text-slate-400">PDF Vectors</span>
              <p className="mt-1 text-base font-semibold text-amber-300">
                {session.report.features_by_source.pdf_vectors ?? 0}
              </p>
            </div>
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <span className="text-slate-400">Conflicts / Duplicates</span>
              <p className="mt-1 text-base font-semibold text-slate-100">
                {session.report.conflicting_features} / {session.report.duplicate_features}
              </p>
            </div>
            <div className="rounded border border-slate-800 bg-slate-950/60 p-2.5">
              <span className="text-slate-400">Georeferencing</span>
              <p
                className={`mt-1 font-semibold ${
                  session.georeferencing.status === "georeferenced" ? "text-emerald-400" : "text-amber-300"
                }`}
              >
                {session.georeferencing.status.toUpperCase()}
              </p>
            </div>
          </div>

          {/* PDF Georeferencing Alignment Helper */}
          {hasPdf && session.georeferencing.status === "unreferenced" && (
            <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 space-y-2.5">
              <p className="font-medium text-amber-200">
                PDF Georeferencing Required: Align extracted PDF shapes to a target EPSG:4326 bounding box.
              </p>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-5 items-end">
                {(["Min Lon", "Min Lat", "Max Lon", "Max Lat"] as const).map((lbl, idx) => (
                  <div key={lbl}>
                    <label className="block text-slate-300 mb-1">{lbl}</label>
                    <input
                      type="number"
                      step="0.0005"
                      value={targetBbox[idx]}
                      onChange={(e) => {
                        const next = [...targetBbox] as [number, number, number, number];
                        next[idx] = Number(e.target.value);
                        setTargetBbox(next);
                      }}
                      className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1 text-slate-100"
                    />
                  </div>
                ))}
                <button
                  type="button"
                  onClick={handleGeoreference}
                  className="rounded bg-amber-600 px-3 py-1.5 font-semibold text-white hover:bg-amber-500"
                >
                  Align PDF
                </button>
              </div>
            </div>
          )}

          {/* Conflict Review */}
          {session.conflicts.length > 0 && (
            <div className="space-y-2">
              <p className="font-semibold text-slate-200">Conflicts Requiring Review ({session.conflicts.length}):</p>
              {session.conflicts.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded border border-slate-800 bg-slate-950/70 px-3 py-2"
                >
                  <span className="text-slate-300">{c.reason}</span>
                  <select
                    value={resolutions[c.id] || c.resolution}
                    onChange={(e) =>
                      setResolutions({ ...resolutions, [c.id]: e.target.value as ConflictResolution })
                    }
                    className="rounded border border-slate-700 bg-slate-900 px-2 py-1 text-slate-200"
                  >
                    <option value="keep_primary">Keep GeoJSON (Primary)</option>
                    <option value="keep_both">Keep Both</option>
                    <option value="keep_secondary">Keep PDF (Secondary)</option>
                  </select>
                </div>
              ))}
            </div>
          )}

          {/* Admin Confirmation & Phase 3 Trigger */}
          <label className="flex items-center gap-2 pt-1 text-slate-200 cursor-pointer">
            <input
              type="checkbox"
              checked={adminConfirmed}
              onChange={(e) => setAdminConfirmed(e.target.checked)}
              className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-cyan-500"
            />
            <CheckCircle2 className="h-4 w-4 text-emerald-400" />
            <span>I have reviewed the extracted resources and confirm integration into the 3D generation engine.</span>
          </label>

          <button
            type="button"
            disabled={!adminConfirmed || integrating || session.georeferencing.status !== "georeferenced"}
            onClick={handleIntegrateAndGenerate}
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-emerald-500 disabled:cursor-not-allowed disabled:opacity-40"
          >
            {integrating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Box className="h-4 w-4" />}
            {integrating ? "Integrating & Generating 3D..." : "Integrate & Generate 3D Digital Twin"}
          </button>
        </div>
      )}
    </div>
  );
}
