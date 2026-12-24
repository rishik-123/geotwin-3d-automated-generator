/**
 * Uploaded Files workflow: drag-and-drop GeoJSON/PDF/image upload, georeferencing, conflict review, and 3D generation.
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
import { formatBytes } from "../utils/formatters";
import { Badge } from "./ui/Badge";
import { FieldLabel } from "./ui/FieldLabel";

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
        const name = projectName.trim().length >= 2 ? projectName.trim() : "Site Plan Digital Twin";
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
        <FieldLabel htmlFor="wr-project-name" hint="Optional">
          Project Name
        </FieldLabel>
        <input
          id="wr-project-name"
          type="text"
          value={projectName}
          onChange={(e) => setProjectName(e.target.value)}
          placeholder="e.g., Campus Site Plan Twin"
          className="studio-input"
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
        className={`rounded-xl border-2 border-dashed p-7 text-center transition ${
          dragOver
            ? "border-teal-600 bg-teal-50/70"
            : "border-slate-300 bg-slate-50/70 hover:border-slate-400"
        }`}
      >
        <div className="mx-auto mb-2.5 flex h-10 w-10 items-center justify-center rounded-lg bg-white border border-slate-200 text-teal-700">
          <Upload className="h-5 w-5" />
        </div>
        <p className="text-sm font-medium text-slate-800">
          Drop GeoJSON, Site Plan PDFs, or Site Photos here
        </p>
        <p className="mt-1 text-xs text-slate-500">
          Supports <code className="font-mono">.geojson</code>, <code className="font-mono">.json</code>,{" "}
          <code className="font-mono">.pdf</code>, <code className="font-mono">.jpg</code>,{" "}
          <code className="font-mono">.png</code>
        </p>
        <label className="mt-4 inline-flex cursor-pointer items-center gap-2 studio-btn-secondary text-xs">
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
        <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Uploaded Resource List */}
      {hasResources && session && (
        <div className="space-y-3 rounded-xl border border-slate-200 bg-slate-50/60 p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold text-slate-900">
              Uploaded Files ({session.resources.length})
            </h3>
            <button
              type="button"
              onClick={handleProcess}
              disabled={processing}
              className="studio-btn-primary py-1.5 px-3.5 text-xs"
            >
              {processing ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <FileCheck2 className="h-3.5 w-3.5" />}
              {processing ? "Processing..." : "Process Files"}
            </button>
          </div>

          <div className="space-y-2">
            {session.resources.map((res) => (
              <div
                key={res.id}
                className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-white px-3.5 py-2.5 text-xs"
              >
                <div className="flex items-center gap-2.5">
                  {res.resource_type === "pdf" ? (
                    <FileText className="h-4 w-4 text-amber-600" />
                  ) : res.resource_type === "image" ? (
                    <ImageIcon className="h-4 w-4 text-teal-600" />
                  ) : (
                    <MapPin className="h-4 w-4 text-sky-600" />
                  )}
                  <span className="font-medium text-slate-900">{res.filename}</span>
                  <span className="text-slate-400">
                    {res.resource_type.toUpperCase()} · {formatBytes(res.size_bytes)}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  {res.resource_type === "pdf" && res.page_count && res.page_count > 1 && (
                    <label className="flex items-center gap-1.5 text-[11px] text-slate-500">
                      Page:
                      <select
                        value={(pdfPages[res.id] || res.selected_pages || [1])[0]}
                        onChange={(e) => setPdfPages({ ...pdfPages, [res.id]: [Number(e.target.value)] })}
                        className="rounded border border-slate-200 bg-white px-1.5 py-0.5 text-slate-800"
                      >
                        {Array.from({ length: res.page_count }, (_, i) => i + 1).map((p) => (
                          <option key={p} value={p}>
                            {p} / {res.page_count}
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                  <Badge
                    tone={res.status === "processed" ? "teal" : res.status === "failed" ? "red" : "neutral"}
                    className="uppercase text-[10px]"
                  >
                    {res.status}
                  </Badge>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Extraction Preview & Georeferencing */}
      {session?.report && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 text-xs">
          <h3 className="text-sm font-semibold text-slate-900">Extraction &amp; Alignment Summary</h3>
          <div className="grid gap-3 sm:grid-cols-4">
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">GeoJSON Features</span>
              <p className="mt-1 text-base font-semibold text-slate-900">
                {session.report.features_by_source.geojson ?? 0}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">PDF Vectors</span>
              <p className="mt-1 text-base font-semibold text-slate-900">
                {session.report.features_by_source.pdf_vectors ?? 0}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">Conflicts / Duplicates</span>
              <p className="mt-1 text-base font-semibold text-slate-900">
                {session.report.conflicting_features} / {session.report.duplicate_features}
              </p>
            </div>
            <div className="rounded-lg border border-slate-200 bg-slate-50 p-3">
              <span className="text-slate-500">Georeferencing</span>
              <p
                className={`mt-1 font-semibold ${
                  session.georeferencing.status === "georeferenced" ? "text-teal-700" : "text-amber-700"
                }`}
              >
                {session.georeferencing.status.toUpperCase()}
              </p>
            </div>
          </div>

          {hasPdf && session.georeferencing.status === "unreferenced" && (
            <div className="rounded-lg border border-amber-200 bg-amber-50 p-3.5 space-y-2.5">
              <p className="font-medium text-amber-900">
                PDF Georeferencing Required: Align extracted PDF geometry to a target EPSG:4326 bounding box.
              </p>
              <div className="grid grid-cols-2 gap-2 sm:grid-cols-5 items-end">
                {(["Min Lon", "Min Lat", "Max Lon", "Max Lat"] as const).map((lbl, idx) => (
                  <div key={lbl}>
                    <label className="block text-slate-600 mb-1">{lbl}</label>
                    <input
                      type="number"
                      step="0.0005"
                      value={targetBbox[idx]}
                      onChange={(e) => {
                        const next = [...targetBbox] as [number, number, number, number];
                        next[idx] = Number(e.target.value);
                        setTargetBbox(next);
                      }}
                      className="studio-input py-1 text-xs font-mono"
                    />
                  </div>
                ))}
                <button
                  type="button"
                  onClick={handleGeoreference}
                  className="rounded-lg bg-amber-600 px-3 py-1.5 font-medium text-white hover:bg-amber-700"
                >
                  Align PDF
                </button>
              </div>
            </div>
          )}

          {session.conflicts.length > 0 && (
            <div className="space-y-2">
              <p className="font-semibold text-slate-800">
                Conflicts Requiring Review ({session.conflicts.length}):
              </p>
              {session.conflicts.map((c) => (
                <div
                  key={c.id}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2"
                >
                  <span className="text-slate-700">{c.reason}</span>
                  <select
                    value={resolutions[c.id] || c.resolution}
                    onChange={(e) =>
                      setResolutions({ ...resolutions, [c.id]: e.target.value as ConflictResolution })
                    }
                    className="rounded-md border border-slate-200 bg-white px-2 py-1 text-slate-800"
                  >
                    <option value="keep_primary">Keep GeoJSON (Primary)</option>
                    <option value="keep_both">Keep Both</option>
                    <option value="keep_secondary">Keep PDF (Secondary)</option>
                  </select>
                </div>
              ))}
            </div>
          )}

          <label className="flex items-center gap-2 pt-1 text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={adminConfirmed}
              onChange={(e) => setAdminConfirmed(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-teal-700 focus:ring-teal-600"
            />
            <CheckCircle2 className="h-4 w-4 text-teal-600 shrink-0" />
            <span>I have reviewed the extracted resources and confirm 3D generation.</span>
          </label>

          <button
            type="button"
            disabled={!adminConfirmed || integrating || session.georeferencing.status !== "georeferenced"}
            onClick={handleIntegrateAndGenerate}
            className="studio-btn-primary py-2.5"
          >
            {integrating ? <Loader2 className="h-4 w-4 animate-spin" /> : <Box className="h-4 w-4" />}
            {integrating ? "Generating 3D Scene..." : "Integrate & Generate 3D Digital Twin"}
          </button>
        </div>
      )}
    </div>
  );
}
