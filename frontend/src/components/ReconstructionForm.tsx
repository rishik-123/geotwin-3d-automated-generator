/**
 * 3D Reconstruction form for uploading LiDAR point clouds (LAS/LAZ/PLY) or photogrammetry image sets.
 */
import { useEffect, useState } from "react";
import { AlertTriangle, Box, Camera, CheckCircle2, Cloud, Cpu, FileUp, Loader2 } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AssetRole,
  ReconstructionConfig,
  ReconstructionMode,
  ReconstructionSessionResponse,
  SurfaceMethod,
} from "../types/api";
import { formatBytes } from "../utils/formatters";
import { FieldLabel } from "./ui/FieldLabel";

interface Props {
  onOpenViewer: (modelUrl: string, projectName: string) => void;
}

export function ReconstructionForm({ onOpenViewer }: Props) {
  const [projectName, setProjectName] = useState("3D Scan Reconstruction");
  const [mode, setMode] = useState<ReconstructionMode>("lidar");
  const [session, setSession] = useState<ReconstructionSessionResponse | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [surfaceMethod, setSurfaceMethod] = useState<SurfaceMethod>("poisson");
  const [voxelSize, setVoxelSize] = useState<number>(0);
  const [poissonDepth, setPoissonDepth] = useState<number>(8);
  const [runGroundSeg, setRunGroundSeg] = useState<boolean>(true);
  const [matcherType, setMatcherType] = useState<"exhaustive" | "sequential">("exhaustive");

  useEffect(() => {
    if (!session || session.status !== "running") return;
    const timer = setInterval(async () => {
      try {
        const updated = await apiClient.getReconstructionSession(session.id);
        setSession(updated);
      } catch {
        // ignore transient poll error
      }
    }, 600);
    return () => clearInterval(timer);
  }, [session?.id, session?.status]);

  const ensureSession = async (): Promise<ReconstructionSessionResponse> => {
    if (session && session.mode === mode) return session;
    const created = await apiClient.createReconstructionSession(projectName.trim() || "3D Scan Twin", mode);
    setSession(created);
    return created;
  };

  const handleUpload = async (role: AssetRole, fileList: FileList | null) => {
    if (!fileList || fileList.length === 0) return;
    setBusy(true);
    setError(null);
    try {
      const s = await ensureSession();
      await apiClient.uploadReconstructionAssets(s.id, role, Array.from(fileList));
      const refreshed = await apiClient.getReconstructionSession(s.id);
      setSession(refreshed);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
    } finally {
      setBusy(false);
    }
  };

  const handleRun = async () => {
    if (!session) return;
    setBusy(true);
    setError(null);
    const config: ReconstructionConfig = {
      surface_method: surfaceMethod,
      voxel_size: voxelSize,
      sor_nb_neighbors: 20,
      sor_std_ratio: 2.0,
      poisson_depth: poissonDepth,
      poisson_density_quantile: 0.05,
      run_ground_segmentation: runGroundSeg,
      matcher_type: matcherType,
      max_image_size: 1600,
    };
    try {
      const updated = await apiClient.runReconstruction(session.id, config);
      setSession(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start reconstruction");
    } finally {
      setBusy(false);
    }
  };

  const report = session?.quality_report;

  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        <div>
          <FieldLabel>Project Name</FieldLabel>
          <input
            type="text"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            disabled={!!session}
            className="studio-input disabled:bg-slate-50 disabled:text-slate-500"
          />
        </div>
        <div>
          <FieldLabel>Reconstruction Workflow</FieldLabel>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={!!session}
              onClick={() => setMode("lidar")}
              className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                mode === "lidar"
                  ? "border-teal-600 bg-teal-50 text-teal-800"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              } disabled:opacity-60`}
            >
              <Cpu className="h-4 w-4" />
              LiDAR / Point Cloud
            </button>
            <button
              type="button"
              disabled={!!session}
              onClick={() => setMode("photogrammetry")}
              className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-medium transition ${
                mode === "photogrammetry"
                  ? "border-teal-600 bg-teal-50 text-teal-800"
                  : "border-slate-200 bg-white text-slate-600 hover:bg-slate-50"
              } disabled:opacity-60`}
            >
              <Camera className="h-4 w-4" />
              Photogrammetry (COLMAP)
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Upload Area */}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/70 p-5 text-center transition hover:border-teal-600">
          <FileUp className="h-6 w-6 text-teal-700" />
          <span className="mt-2 text-sm font-medium text-slate-900">
            {mode === "lidar"
              ? "Point Cloud (.las, .laz, .ply)"
              : "Overlapping Photos (.jpg, .png)"}
          </span>
          <span className="mt-1 text-xs text-slate-500">
            Upload this or a Reference Geometry (.glb/.obj/.ply)
          </span>
          <input
            type="file"
            multiple={mode === "photogrammetry"}
            accept={mode === "lidar" ? ".las,.laz,.ply" : ".jpg,.jpeg,.png"}
            onChange={(e) => handleUpload(mode === "lidar" ? "point_cloud" : "image", e.target.files)}
            className="hidden"
          />
        </label>

        <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-300 bg-slate-50/70 p-5 text-center transition hover:border-teal-600">
          <Cloud className="h-6 w-6 text-slate-600" />
          <span className="mt-2 text-sm font-medium text-slate-900">
            Optional Reference Geometry (.ply, .obj, .glb)
          </span>
          <span className="mt-1 text-xs text-slate-500">
            Run standalone or compare Chamfer / RMSE accuracy
          </span>
          <input
            type="file"
            accept=".ply,.obj,.glb,.gltf,.stl"
            onChange={(e) => handleUpload("reference_geometry", e.target.files)}
            className="hidden"
          />
        </label>
      </div>

      {/* Processing Options */}
      <div className="grid gap-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4 md:grid-cols-4">
        <div>
          <label className="block text-xs font-medium text-slate-600">Surface Method</label>
          <select
            value={surfaceMethod}
            onChange={(e) => setSurfaceMethod(e.target.value as SurfaceMethod)}
            className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
          >
            <option value="poisson">Poisson Reconstruction</option>
            <option value="ball_pivoting">Ball Pivoting</option>
            <option value="alpha_shape">Alpha Shape</option>
          </select>
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600">Voxel Downsample (m)</label>
          <input
            type="number"
            min={0}
            step={0.1}
            value={voxelSize}
            onChange={(e) => setVoxelSize(Number(e.target.value))}
            className="studio-input mt-1 py-1.5 text-xs"
          />
        </div>
        <div>
          <label className="block text-xs font-medium text-slate-600">Poisson Octree Depth</label>
          <input
            type="number"
            min={4}
            max={12}
            value={poissonDepth}
            onChange={(e) => setPoissonDepth(Number(e.target.value))}
            className="studio-input mt-1 py-1.5 text-xs"
          />
        </div>
        {mode === "lidar" ? (
          <label className="flex items-center gap-2 pt-5 text-xs text-slate-700 cursor-pointer">
            <input
              type="checkbox"
              checked={runGroundSeg}
              onChange={(e) => setRunGroundSeg(e.target.checked)}
              className="rounded border-slate-300 text-teal-700"
            />
            RANSAC Ground Segmentation
          </label>
        ) : (
          <div>
            <label className="block text-xs font-medium text-slate-600">COLMAP Matcher</label>
            <select
              value={matcherType}
              onChange={(e) => setMatcherType(e.target.value as "exhaustive" | "sequential")}
              className="mt-1 w-full rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs text-slate-800"
            >
              <option value="exhaustive">Exhaustive</option>
              <option value="sequential">Sequential</option>
            </select>
          </div>
        )}
      </div>

      {/* Uploaded Assets List */}
      {session && session.assets.length > 0 && (
        <div className="space-y-2">
          <div className="text-xs font-semibold text-slate-600">
            Uploaded Assets ({session.assets.length})
          </div>
          <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
            {session.assets.map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-xs"
              >
                <div>
                  <span className="font-medium text-slate-900">{a.filename}</span>
                  <span className="ml-2 rounded bg-teal-50 border border-teal-200 px-1.5 py-0.5 text-[10px] text-teal-800">
                    {a.role}
                  </span>
                </div>
                <div className="text-slate-500 font-mono text-[11px]">
                  {formatBytes(a.size_bytes)} · {a.storage_backend}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Action & Status */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <button
          type="button"
          disabled={!session || session.assets.length === 0 || busy || session.status === "running"}
          onClick={handleRun}
          className="studio-btn-primary py-2.5"
        >
          {session?.status === "running" || busy ? (
            <Loader2 className="h-4 w-4 animate-spin" />
          ) : (
            <Cpu className="h-4 w-4" />
          )}
          Run 3D Reconstruction
        </button>

        {session?.model_url && (
          <button
            type="button"
            onClick={() => onOpenViewer(session.model_url!, session.project_name)}
            className="studio-btn-secondary text-xs"
          >
            <Box className="h-4 w-4 text-teal-700" />
            Open Reconstructed Model
          </button>
        )}
      </div>

      {/* Progress & Report */}
      {session && (
        <div className="space-y-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-slate-900">{session.current_stage}</span>
            <span className="font-mono text-teal-700">
              {session.status.toUpperCase()} ({session.progress_percent}%)
            </span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-200">
            <div
              className="h-full bg-teal-600 transition-all"
              style={{ width: `${session.progress_percent}%` }}
            />
          </div>

          {report && (
            <div className="grid gap-3 pt-2 text-xs md:grid-cols-3">
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <div className="text-slate-500">Points / Images</div>
                <div className="mt-1 font-semibold text-slate-900">
                  {report.imported_point_count.toLocaleString()} pts
                  {report.input_image_count > 0 && ` · ${report.registered_image_count}/${report.input_image_count} imgs`}
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <div className="text-slate-500">Reconstructed Mesh</div>
                <div className="mt-1 font-semibold text-slate-900">
                  {report.reconstructed_vertex_count.toLocaleString()} verts ·{" "}
                  {report.reconstructed_face_count.toLocaleString()} faces
                </div>
              </div>
              <div className="rounded-lg border border-slate-200 bg-white p-3">
                <div className="text-slate-500">Alignment &amp; CRS</div>
                <div className="mt-1 flex items-center gap-1 font-semibold text-teal-700">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  {report.alignment_status} ({report.crs || report.unit})
                </div>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
