/**
 * Mode B (Without Resources) workflow: Nominatim location search, AOI boundary confirmation, and automated acquisition.
 */
import { useState, type FormEvent } from "react";
import { AlertTriangle, CheckCircle2, Loader2, MapPin, Search } from "lucide-react";
import { apiClient } from "../api/client";
import type {
  AOIValidationResult,
  GeocodingCandidate,
  JobCreateRequest,
} from "../types/api";
import { Map2DPreview } from "./Map2DPreview";

interface Props {
  onSubmit: (payload: JobCreateRequest) => Promise<void>;
  submitting: boolean;
}

export function WithoutResourcesForm({ onSubmit, submitting }: Props) {
  const [projectName, setProjectName] = useState("");
  const [query, setQuery] = useState("");
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<GeocodingCandidate[]>([]);
  const [selectedCandidate, setSelectedCandidate] = useState<GeocodingCandidate | null>(null);

  const [bbox, setBbox] = useState<[number, number, number, number] | null>(null);
  const [aoiValidation, setAoiValidation] = useState<AOIValidationResult | null>(null);
  const [aoiError, setAoiError] = useState<string | null>(null);
  const [validatingAoi, setValidatingAoi] = useState(false);
  const [confirmed, setConfirmed] = useState(false);

  const validateBoundary = async (nextBbox: [number, number, number, number]) => {
    setValidatingAoi(true);
    setAoiError(null);
    setAoiValidation(null);
    setConfirmed(false);
    try {
      const res = await apiClient.validateAoi(nextBbox);
      setAoiValidation(res);
    } catch (err) {
      setAoiError(err instanceof Error ? err.message : "Boundary validation failed");
    } finally {
      setValidatingAoi(false);
    }
  };

  const handleSearch = async () => {
    const trimmed = query.trim();
    if (trimmed.length < 2) return;
    setSearching(true);
    setSearchError(null);
    setCandidates([]);
    setSelectedCandidate(null);
    setBbox(null);
    setAoiValidation(null);
    setAoiError(null);
    setConfirmed(false);

    try {
      const res = await apiClient.geocode(trimmed, 5);
      if (res.candidates.length === 0) {
        setSearchError(`No locations found for "${trimmed}". Try a more specific address or place name.`);
        return;
      }
      setCandidates(res.candidates);
      if (res.candidates.length === 1) {
        const only = res.candidates[0];
        setSelectedCandidate(only);
        setBbox(only.bbox);
        await validateBoundary(only.bbox);
      }
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Location search failed");
    } finally {
      setSearching(false);
    }
  };

  const handleSelectCandidate = async (candidate: GeocodingCandidate) => {
    setSelectedCandidate(candidate);
    setBbox(candidate.bbox);
    await validateBoundary(candidate.bbox);
  };

  const handleBboxChange = (idx: number, value: number) => {
    if (!bbox) return;
    const next = [...bbox] as [number, number, number, number];
    next[idx] = value;
    setBbox(next);
    setConfirmed(false);
    setAoiValidation(null);
  };

  const canSubmit =
    projectName.trim().length >= 2 &&
    Boolean(selectedCandidate) &&
    Boolean(bbox) &&
    Boolean(aoiValidation?.valid) &&
    confirmed;

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!canSubmit || !bbox || !selectedCandidate) return;
    await onSubmit({
      project_name: projectName.trim(),
      mode: "without_resources",
      without_resources: {
        query: query.trim(),
        display_name: selectedCandidate.display_name,
        bbox,
        confirmed,
      },
    });
  };

  return (
    <form onSubmit={handleSubmit} className="space-y-5">
      <div>
        <label htmlFor="wor-project-name" className="block text-sm font-medium text-slate-300 mb-1.5">
          Project Name
        </label>
        <input
          id="wor-project-name"
          type="text"
          required
          minLength={2}
          value={projectName}
          onChange={(e) => setProjectName(e.target.value)}
          placeholder="e.g., Horniman Circle Locality Twin"
          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
        />
      </div>

      <div>
        <label htmlFor="wor-location-query" className="block text-sm font-medium text-slate-300 mb-1.5">
          Location Name or Address
        </label>
        <div className="flex gap-2">
          <input
            id="wor-location-query"
            type="text"
            required
            minLength={2}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Enter city, neighbourhood, landmark, or street address..."
            className="flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3.5 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <button
            type="button"
            onClick={handleSearch}
            disabled={query.trim().length < 2 || searching}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-2 text-sm font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-40"
          >
            {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            Search Location
          </button>
        </div>
      </div>

      {searchError && (
        <div className="rounded-lg border border-rose-500/30 bg-rose-500/10 px-4 py-3 text-xs text-rose-300">
          {searchError}
        </div>
      )}

      {candidates.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-slate-300">
            Select Geocoding Result ({candidates.length} candidate{candidates.length > 1 ? "s" : ""}):
          </p>
          <div className="space-y-1.5 max-h-48 overflow-y-auto">
            {candidates.map((cand) => {
              const isSelected = selectedCandidate?.place_id === cand.place_id;
              return (
                <button
                  key={cand.place_id}
                  type="button"
                  onClick={() => handleSelectCandidate(cand)}
                  className={`w-full rounded-lg border px-3 py-2 text-left text-xs transition ${
                    isSelected
                      ? "border-cyan-500 bg-cyan-500/10 text-cyan-200"
                      : "border-slate-800 bg-slate-900/60 text-slate-300 hover:border-slate-700"
                  }`}
                >
                  <div className="font-medium">{cand.display_name}</div>
                  <div className="mt-0.5 text-[11px] text-slate-400">
                    {cand.lat.toFixed(5)}, {cand.lon.toFixed(5)} • {cand.source_provider}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {bbox && selectedCandidate && (
        <div className="rounded-lg border border-slate-800 bg-slate-900/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-medium text-cyan-300">
              <MapPin className="h-4 w-4" />
              <span>Locality Boundary Preview & Confirmation (EPSG:4326)</span>
            </div>
            {aoiValidation && (
              <span className="rounded bg-emerald-500/15 border border-emerald-500/30 px-2.5 py-0.5 text-[11px] text-emerald-300">
                {aoiValidation.area_km2.toFixed(4)} km² • {aoiValidation.utm_crs}
              </span>
            )}
          </div>

          <Map2DPreview bbox={bbox} heightClass="h-[260px]" />

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 items-end text-xs">
            {(["Min Lon", "Min Lat", "Max Lon", "Max Lat"] as const).map((label, idx) => (
              <div key={label}>
                <label className="block text-slate-400 mb-1">{label}</label>
                <input
                  type="number"
                  step="0.0005"
                  value={bbox[idx]}
                  onChange={(e) => handleBboxChange(idx, Number(e.target.value))}
                  className="w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-200"
                />
              </div>
            ))}
            <button
              type="button"
              onClick={() => validateBoundary(bbox)}
              disabled={validatingAoi}
              className="rounded border border-slate-700 bg-slate-800 px-3 py-1.5 font-medium text-slate-200 hover:bg-slate-700"
            >
              {validatingAoi ? "Validating..." : "Re-validate AOI"}
            </button>
          </div>

          {aoiError && (
            <div className="flex items-center gap-2 rounded-lg border border-rose-500/30 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{aoiError}</span>
            </div>
          )}

          {aoiValidation?.valid && (
            <label className="flex items-center gap-2 pt-1 text-xs text-slate-200 cursor-pointer">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
                className="h-4 w-4 rounded border-slate-600 bg-slate-950 text-cyan-500"
              />
              <CheckCircle2 className="h-4 w-4 text-emerald-400" />
              <span>
                I confirm this {aoiValidation.area_km2.toFixed(4)} km² locality area for OSM, terrain, and 3D acquisition.
              </span>
            </label>
          )}
        </div>
      )}

      <button
        type="submit"
        disabled={!canSubmit || submitting}
        className="inline-flex items-center justify-center rounded-lg bg-cyan-600 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-cyan-500 disabled:cursor-not-allowed disabled:opacity-40"
      >
        {submitting ? "Starting Acquisition..." : "Start Geographic Acquisition"}
      </button>
    </form>
  );
}
