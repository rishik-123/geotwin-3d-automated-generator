/**
 * Location Search workflow: Nominatim location search, boundary confirmation, and automated acquisition.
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
import { Badge } from "./ui/Badge";
import { FieldLabel } from "./ui/FieldLabel";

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
        <FieldLabel htmlFor="wor-project-name" hint="Required">
          Project Name
        </FieldLabel>
        <input
          id="wor-project-name"
          type="text"
          required
          minLength={2}
          value={projectName}
          onChange={(e) => setProjectName(e.target.value)}
          placeholder="e.g., Horniman Circle Locality Twin"
          className="studio-input"
        />
      </div>

      <div>
        <FieldLabel htmlFor="wor-location-query" hint="Any address, landmark, or neighborhood">
          Location Name or Address
        </FieldLabel>
        <div className="flex flex-wrap gap-2">
          <input
            id="wor-location-query"
            type="text"
            required
            minLength={2}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Enter city, neighbourhood, landmark, or street address..."
            className="studio-input flex-1 min-w-[220px]"
          />
          <button
            type="button"
            onClick={handleSearch}
            disabled={query.trim().length < 2 || searching}
            className="studio-btn-secondary"
          >
            {searching ? <Loader2 className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            Search Location
          </button>
        </div>
      </div>

      {searchError && (
        <div className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-xs text-rose-700">
          {searchError}
        </div>
      )}

      {candidates.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-slate-600">
            Select a location ({candidates.length} result{candidates.length > 1 ? "s" : ""}):
          </p>
          <div className="space-y-1.5 max-h-52 overflow-y-auto pr-1">
            {candidates.map((cand) => {
              const isSelected = selectedCandidate?.place_id === cand.place_id;
              return (
                <button
                  key={cand.place_id}
                  type="button"
                  onClick={() => handleSelectCandidate(cand)}
                  className={`w-full rounded-lg border px-3.5 py-2.5 text-left text-xs transition ${
                    isSelected
                      ? "border-teal-600 bg-teal-50/70 text-slate-900"
                      : "border-slate-200 bg-slate-50/60 text-slate-700 hover:border-slate-300 hover:bg-white"
                  }`}
                >
                  <div className="font-medium">{cand.display_name}</div>
                  <div className="mt-0.5 text-[11px] font-mono text-slate-500">
                    {cand.lat.toFixed(5)}, {cand.lon.toFixed(5)} · {cand.source_provider}
                  </div>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {bbox && selectedCandidate && (
        <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-4 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-medium text-slate-900">
              <MapPin className="h-4 w-4 text-teal-700" />
              <span>Area Boundary Preview (EPSG:4326)</span>
            </div>
            {aoiValidation && (
              <Badge tone="teal">
                {aoiValidation.area_km2.toFixed(4)} km² · {aoiValidation.utm_crs}
              </Badge>
            )}
          </div>

          <Map2DPreview bbox={bbox} heightClass="h-[260px]" />

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-5 items-end text-xs">
            {(["Min Lon", "Min Lat", "Max Lon", "Max Lat"] as const).map((label, idx) => (
              <div key={label}>
                <label className="block text-slate-500 mb-1">{label}</label>
                <input
                  type="number"
                  step="0.0005"
                  value={bbox[idx]}
                  onChange={(e) => handleBboxChange(idx, Number(e.target.value))}
                  className="studio-input py-1.5 text-xs font-mono"
                />
              </div>
            ))}
            <button
              type="button"
              onClick={() => validateBoundary(bbox)}
              disabled={validatingAoi}
              className="studio-btn-secondary py-1.5 text-xs"
            >
              {validatingAoi ? "Validating..." : "Re-validate AOI"}
            </button>
          </div>

          {aoiError && (
            <div className="flex items-center gap-2 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-xs text-rose-700">
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{aoiError}</span>
            </div>
          )}

          {aoiValidation?.valid && (
            <label className="flex items-center gap-2 pt-1 text-xs text-slate-700 cursor-pointer">
              <input
                type="checkbox"
                checked={confirmed}
                onChange={(e) => setConfirmed(e.target.checked)}
                className="h-4 w-4 rounded border-slate-300 text-teal-700 focus:ring-teal-600"
              />
              <CheckCircle2 className="h-4 w-4 text-teal-600 shrink-0" />
              <span>
                Confirm this {aoiValidation.area_km2.toFixed(4)} km² boundary for OSM, terrain, and 3D generation.
              </span>
            </label>
          )}
        </div>
      )}

      <button
        type="submit"
        disabled={!canSubmit || submitting}
        className="studio-btn-primary py-2.5"
      >
        {submitting ? "Starting Acquisition..." : "Start Geographic Acquisition"}
      </button>
    </form>
  );
}
