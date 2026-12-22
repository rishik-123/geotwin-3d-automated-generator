/**
 * Phase 5 Advanced 3D Reconstruction form for uploading LiDAR point clouds (LAS/LAZ/PLY) or photogrammetry image sets.
 */
import { useEffect, useState } from "react";
import { Box, Camera, CheckCircle2, Cloud, Cpu, FileUp, Loader2, AlertTriangle } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AssetRole,
  ReconstructionConfig,
  ReconstructionMode,
  ReconstructionSessionResponse,
  SurfaceMethod,
} from "../types/api";

interface Props {
  onOpenViewer: (modelUrl: string, projectName: string) => void;
}

export function ReconstructionForm({ onOpenViewer }: Props) {
  const [projectName, setProjectName] = useState("Phase 5 Reconstruction");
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
    const created = await apiClient.createReconstructionSession(projectName.trim() || "Phase 5 Twin", mode);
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
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Project Name
          </label>
          <input
            type="text"
            value={projectName}
            onChange={(e) => setProjectName(e.target.value)}
            disabled={!!session}
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-white focus:border-cyan-500 focus:outline-none disabled:opacity-60"
          />
        </div>
        <div>
          <label className="block text-xs font-medium uppercase tracking-wider text-slate-400">
            Reconstruction Workflow
          </label>
          <div className="mt-1.5 flex gap-2">
            <button
              type="button"
              disabled={!!session}
              onClick={() => setMode("lidar")}
              className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                mode === "lidar"
                  ? "border-cyan-500 bg-cyan-500/20 text-cyan-300"
                  : "border-slate-700 bg-slate-950 text-slate-400"
              } disabled:opacity-60`}
            >
              <Cpu className="h-4 w-4" />
              LiDAR / Point Cloud
            </button>
            <button
              type="button"
              disabled={!!session}
              onClick={() => setMode("photogrammetry")}
              className={`flex flex-1 items-center justify-center gap-2 rounded-lg border px-3 py-2 text-xs font-semibold transition ${
                mode === "photogrammetry"
                  ? "border-cyan-500 bg-cyan-500/20 text-cyan-300"
                  : "border-slate-700 bg-slate-950 text-slate-400"
              } disabled:opacity-60`}
            >
              <Camera className="h-4 w-4" />
              COLMAP Photogrammetry
            </button>
          </div>
        </div>
      </div>

      {error && (
        <div className="flex items-start gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-4 py-3 text-sm text-rose-300">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      {/* Upload Area */}
      <div className="grid gap-4 md:grid-cols-2">
        <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-5 text-center transition hover:border-cyan-500/60">
          <FileUp className="h-6 w-6 text-cyan-400" />
          <span className="mt-2 text-sm font-medium text-white">
            {mode === "lidar"
              ? "Optional Point Cloud (.las, .laz, .ply)"
              : "Optional Overlapping Photos (.jpg, .png)"}
          </span>
          <span className="mt-1 text-xs text-slate-400">
            Upload either this OR a Reference Geometry (.glb/.obj/.ply)
          </span>
          <input
            type="file"
            multiple={mode === "photogrammetry"}
            accept={mode === "lidar" ? ".las,.laz,.ply" : ".jpg,.jpeg,.png"}
            onChange={(e) => handleUpload(mode === "lidar" ? "point_cloud" : "image", e.target.files)}
            className="hidden"
          />
        </label>

        <label className="flex cursor-pointer flex-col items-center justify-center rounded-xl border border-dashed border-slate-700 bg-slate-950/60 p-5 text-center transition hover:border-emerald-500/60">
          <Cloud className="h-6 w-6 text-emerald-400" />
          <span className="mt-2 text-sm font-medium text-white">
            Optional Reference Geometry (.ply, .obj, .glb)
          </span>
          <span className="mt-1 text-xs text-slate-400">
            Can run standalone or compare ground-truth Chamfer/RMSE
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
      <div className="grid gap-4 rounded-xl border border-slate-800 bg-slate-950/50 p-4 md:grid-cols-4">
        <div>
          <label className="block text-xs text-slate-400">Surface Method</label>
          <select
            value={surfaceMethod}
            onChange={(e) => setSurfaceMethod(e.target.value as SurfaceMethod)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
          >
            <option value="poisson">Poisson Reconstruction</option>
            <option value="ball_pivoting">Ball Pivoting</option>
            <option value="alpha_shape">Alpha Shape</option>
          </select>
        </div>
        <div>
          <label className="block text-xs text-slate-400">Voxel Downsample (m, 0=off)</label>
          <input
            type="number"
            min={0}
            step={0.1}
            value={voxelSize}
            onChange={(e) => setVoxelSize(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
          />
        </div>
        <div>
          <label className="block text-xs text-slate-400">Poisson Octree Depth</label>
          <input
            type="number"
            min={4}
            max={12}
            value={poissonDepth}
            onChange={(e) => setPoissonDepth(Number(e.target.value))}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
          />
        </div>
        {mode === "lidar" ? (
          <label className="flex items-center gap-2 pt-5 text-xs text-slate-300">
            <input
              type="checkbox"
              checked={runGroundSeg}
              onChange={(e) => setRunGroundSeg(e.target.checked)}
              className="rounded border-slate-700 bg-slate-900"
            />
            RANSAC Ground Segmentation
          </label>
        ) : (
          <div>
            <label className="block text-xs text-slate-400">COLMAP Matcher</label>
            <select
              value={matcherType}
              onChange={(e) => setMatcherType(e.target.value as "exhaustive" | "sequential")}
              className="mt-1 w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-white"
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
          <div className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Uploaded Assets in RustFS ({session.assets.length})
          </div>
          <div className="max-h-48 space-y-1.5 overflow-y-auto pr-1">
            {session.assets.map((a) => (
              <div
                key={a.id}
                className="flex items-center justify-between rounded-lg border border-slate-800 bg-slate-950/70 px-3 py-2 text-xs"
              >
                <div>
                  <span className="font-medium text-white">{a.filename}</span>
                  <span className="ml-2 rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-cyan-300">
                    {a.role}
                  </span>
                </div>
                <div className="text-slate-400">
                  {(a.size_bytes / 1024).toFixed(1)} KB • {a.storage_backend}://{a.bucket}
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
          className="inline-flex items-center gap-2 rounded-lg bg-cyan-600 px-5 py-2.5 text-sm font-semibold text-white hover:bg-cyan-500 disabled:opacity-40"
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
            className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-500"
          >
            <Box className="h-4 w-4" />
            Open Reconstructed Model in 3D Viewer
          </button>
        )}
      </div>

      {/* Progress & Report */}
      {session && (
        <div className="space-y-4 rounded-xl border border-slate-800 bg-slate-950/60 p-4">
          <div className="flex items-center justify-between text-xs">
            <span className="font-semibold text-white">{session.current_stage}</span>
            <span className="text-cyan-300">
              {session.status.toUpperCase()} ({session.progress_percent}%)
            </span>
          </div>
          <div className="h-2 w-full overflow-hidden rounded-full bg-slate-800">
            <div
              className="h-full bg-cyan-500 transition-all"
              style={{ width: `${session.progress_percent}%` }}
            />
          </div>

          {report && (
            <div className="grid gap-3 pt-2 text-xs md:grid-cols-3">
              <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
                <div className="text-slate-400">Points / Images</div>
                <div className="mt-1 font-semibold text-white">
                  {report.imported_point_count.toLocaleString()} pts
                  {report.input_image_count > 0 && ` • ${report.registered_image_count}/${report.input_image_count} imgs`}
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
                <div className="text-slate-400">Reconstructed Mesh</div>
                <div className="mt-1 font-semibold text-white">
                  {report.reconstructed_vertex_count.toLocaleString()} verts •{" "}
                  {report.reconstructed_face_count.toLocaleString()} faces
                </div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-3">
                <div className="text-slate-400">Alignment & CRS</div>
                <div className="mt-1 flex items-center gap-1 font-semibold text-emerald-300">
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
