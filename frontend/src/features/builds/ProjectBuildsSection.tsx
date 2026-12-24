import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";

import {
  deleteBuild,
  getBuild,
  listProjectBuilds,
  uploadAndBuild,
  type BuildDetail,
  type BuildStatus,
  type BuildSummary,
} from "../../services/builds";

type ProjectBuildsSectionProps = {
  projectId: string;
};

const MAX_UPLOAD_BYTES = 25_000_000; // 25 MB (exact decimal bytes)
const MAX_UPLOAD_MB = 25;

const STATUS_BADGE: Record<BuildStatus, string> = {
  validating: "border-amber-200 bg-amber-50 text-amber-700",
  building: "border-blue-200 bg-blue-50 text-blue-700",
  succeeded: "border-emerald-200 bg-emerald-50 text-emerald-700",
  failed: "border-red-200 bg-red-50 text-red-700",
  timed_out: "border-amber-200 bg-amber-50 text-amber-700",
};

function formatBytes(bytes: number): string {
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KiB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(2)} MiB`;
}

export function ProjectBuildsSection({ projectId }: ProjectBuildsSectionProps) {
  const [builds, setBuilds] = useState<BuildSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [dockerfilePath, setDockerfilePath] = useState("Dockerfile");
  const [selectedBuild, setSelectedBuild] = useState<BuildDetail | null>(null);
  const [loadingDetail, setLoadingDetail] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadBuilds = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setBuilds(await listProjectBuilds(projectId));
    } catch (loadError) {
      setError(
        loadError instanceof Error ? loadError.message : "Could not load builds.",
      );
    } finally {
      setLoading(false);
    }
  }, [projectId]);

  useEffect(() => {
    setSelectedBuild(null);
    void loadBuilds();
  }, [loadBuilds]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedFile) {
      setError("Please select a .zip source archive to upload.");
      return;
    }
    if (!selectedFile.name.toLowerCase().endsWith(".zip")) {
      setError("Only .zip source archives are supported.");
      return;
    }
    if (selectedFile.size > MAX_UPLOAD_BYTES) {
      setError(`Archive exceeds the ${MAX_UPLOAD_MB} MB upload limit.`);
      return;
    }

    setUploading(true);
    setError(null);
    setNotice(null);
    try {
      const created = await uploadAndBuild(
        projectId,
        selectedFile,
        dockerfilePath,
      );
      setSelectedBuild(created);
      setSelectedFile(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      setNotice(
        created.status === "succeeded"
          ? `Build succeeded: ${created.image_tag ?? created.id}`
          : `Build finished with status "${created.status}".`,
      );
      await loadBuilds();
    } catch (uploadError) {
      setError(
        uploadError instanceof Error
          ? uploadError.message
          : "Source upload failed.",
      );
    } finally {
      setUploading(false);
    }
  }

  async function handleInspectBuild(buildId: string) {
    setLoadingDetail(true);
    setError(null);
    try {
      setSelectedBuild(await getBuild(buildId));
    } catch (detailError) {
      setError(
        detailError instanceof Error
          ? detailError.message
          : "Could not load build details.",
      );
    } finally {
      setLoadingDetail(false);
    }
  }

  async function handleDeleteBuild(build: BuildSummary) {
    if (
      !window.confirm(`Delete build "${build.image_tag ?? build.source_id}"?`)
    ) {
      return;
    }
    setError(null);
    setNotice(null);
    try {
      await deleteBuild(build.id);
      if (selectedBuild?.id === build.id) {
        setSelectedBuild(null);
      }
      setNotice("Build deleted.");
      await loadBuilds();
    } catch (deleteError) {
      setError(
        deleteError instanceof Error
          ? deleteError.message
          : "Could not delete build.",
      );
    }
  }

  return (
    <div className="space-y-6">
      {error ? (
        <p
          className="rounded-lg border border-red-200 bg-red-50 px-4 py-2.5 text-sm text-red-700"
          role="alert"
        >
          {error}
        </p>
      ) : null}
      {notice ? (
        <p
          className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2.5 text-sm text-emerald-700"
          role="status"
        >
          {notice}
        </p>
      ) : null}

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        {/* Upload panel */}
        <form
          onSubmit={handleSubmit}
          className="space-y-4 rounded-lg border border-[#E2E8F0] bg-white p-5 lg:col-span-4"
        >
          <div>
            <h2 className="text-sm font-semibold text-[#172033]">
              Upload source archive
            </h2>
            <p className="mt-0.5 text-xs text-[#64748B]">
              ZIP containing a Dockerfile and source (max {MAX_UPLOAD_MB} MB).
            </p>
          </div>

          <div className="space-y-1.5">
            <label
              className="block text-xs font-medium text-[#172033]"
              htmlFor="build-archive"
            >
              Source ZIP archive
            </label>
            <input
              ref={fileInputRef}
              className="w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 text-xs text-[#172033] file:mr-3 file:rounded-md file:border file:border-[#E2E8F0] file:bg-[#F8FAFC] file:px-2.5 file:py-1 file:text-xs file:font-medium file:text-[#172033] hover:file:bg-[#EFF6FF]"
              id="build-archive"
              type="file"
              accept=".zip,application/zip"
              disabled={uploading}
              onChange={(event) => {
                const file = event.target.files?.[0] ?? null;
                setSelectedFile(file);
              }}
            />
          </div>

          <div className="space-y-1.5">
            <label
              className="block text-xs font-medium text-[#172033]"
              htmlFor="build-dockerfile"
            >
              Dockerfile path
            </label>
            <input
              className="w-full rounded-lg border border-[#CBD5E1] bg-white px-3 py-2 font-mono text-xs text-[#172033] outline-none transition focus:border-[#2563EB] focus:ring-2 focus:ring-[#2563EB]/15"
              id="build-dockerfile"
              value={dockerfilePath}
              disabled={uploading}
              maxLength={255}
              onChange={(event) => setDockerfilePath(event.target.value)}
            />
          </div>

          <button
            className="w-full rounded-lg bg-[#2563EB] px-4 py-2 text-sm font-medium text-white transition hover:bg-[#1E40AF] disabled:cursor-not-allowed disabled:opacity-60"
            type="submit"
            disabled={uploading || !selectedFile}
          >
            {uploading ? "Uploading & building…" : "Upload & build image"}
          </button>
        </form>

        {/* Build history table */}
        <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white lg:col-span-8">
          <div className="flex items-center justify-between gap-2 border-b border-[#E2E8F0] px-5 py-3.5">
            <h2 className="text-sm font-semibold text-[#172033]">
              Build history
            </h2>
            <button
              className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#172033] transition hover:bg-[#F8FAFC] disabled:opacity-60"
              type="button"
              onClick={() => void loadBuilds()}
              disabled={loading || uploading}
            >
              Refresh
            </button>
          </div>

          {loading ? (
            <p className="p-5 text-xs text-[#64748B]">Loading builds…</p>
          ) : builds.length === 0 ? (
            <p className="p-8 text-center text-sm text-[#64748B]">
              No builds yet. Upload a ZIP archive to build your first container
              image.
            </p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full min-w-[560px] text-left text-xs">
                <thead className="border-b border-[#E2E8F0] bg-[#F8FAFC] font-medium text-[#64748B]">
                  <tr>
                    <th className="px-4 py-2.5">Status</th>
                    <th className="px-4 py-2.5">Image &amp; source</th>
                    <th className="px-4 py-2.5">Size / duration</th>
                    <th className="px-4 py-2.5">Created</th>
                    <th className="px-4 py-2.5 text-right">Actions</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#E2E8F0]">
                  {builds.map((build) => (
                    <tr key={build.id} className="hover:bg-[#F8FAFC]">
                      <td className="px-4 py-3 align-top">
                        <span
                          className={`inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium ${STATUS_BADGE[build.status]}`}
                        >
                          {build.status}
                        </span>
                      </td>
                      <td className="max-w-xs px-4 py-3 align-top">
                        <p className="truncate font-mono font-medium text-[#172033]">
                          {build.image_tag ?? build.source_id}
                        </p>
                        <p className="mt-0.5 truncate text-[#64748B]">
                          {build.source_filename} · {build.dockerfile_path}
                        </p>
                        {build.error_summary ? (
                          <p className="mt-1 text-red-700">{build.error_summary}</p>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 align-top text-[#64748B]">
                        <p>{formatBytes(build.source_size_bytes)}</p>
                        {build.duration_ms !== null ? (
                          <p className="mt-0.5 font-mono">
                            {(build.duration_ms / 1000).toFixed(2)}s
                          </p>
                        ) : null}
                      </td>
                      <td className="px-4 py-3 align-top text-[#64748B]">
                        {new Date(build.created_at).toLocaleString()}
                      </td>
                      <td className="px-4 py-3 text-right align-top">
                        <div className="flex items-center justify-end gap-1.5">
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#172033] transition hover:border-[#2563EB] hover:text-[#2563EB]"
                            type="button"
                            onClick={() => void handleInspectBuild(build.id)}
                          >
                            Logs
                          </button>
                          <button
                            className="rounded-md border border-[#E2E8F0] bg-white px-2.5 py-1 text-xs font-medium text-[#64748B] transition hover:border-red-200 hover:bg-red-50 hover:text-red-700"
                            type="button"
                            onClick={() => void handleDeleteBuild(build)}
                          >
                            Delete
                          </button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Build output viewer */}
      {loadingDetail ? (
        <div className="rounded-lg border border-[#E2E8F0] bg-white p-5 text-xs text-[#64748B]">
          Loading build output…
        </div>
      ) : selectedBuild ? (
        <section className="overflow-hidden rounded-lg border border-[#E2E8F0] bg-white">
          <div className="flex flex-wrap items-start justify-between gap-2 border-b border-[#E2E8F0] px-5 py-3.5">
            <div>
              <h3 className="text-sm font-semibold text-[#172033]">
                Build logs — {selectedBuild.image_tag ?? selectedBuild.source_id}
              </h3>
              {selectedBuild.image_digest ? (
                <p className="mt-0.5 break-all font-mono text-[11px] text-[#64748B]">
                  Digest: {selectedBuild.image_digest}
                </p>
              ) : null}
              {selectedBuild.log_truncated ? (
                <p className="mt-1 text-xs text-amber-700">
                  Build output was truncated to stay within the configured log limit.
                </p>
              ) : null}
            </div>
            <button
              className="rounded-md border border-[#E2E8F0] px-2.5 py-1 text-xs font-medium text-[#64748B] hover:bg-[#F8FAFC] hover:text-[#172033]"
              type="button"
              onClick={() => setSelectedBuild(null)}
            >
              Close
            </button>
          </div>
          <div className="p-4">
            <pre className="max-h-80 overflow-auto rounded-md bg-[#0F172A] p-4 font-mono text-xs leading-relaxed whitespace-pre-wrap text-slate-100">
              {selectedBuild.log_output || "(No build output captured.)"}
            </pre>
          </div>
        </section>
      ) : null}
    </div>
  );
}
