import { useEffect, useMemo, useRef, useState, useCallback } from "react";
import type { CSSProperties, ChangeEvent, DragEvent } from "react";
import { invoke } from "@tauri-apps/api/core";
// NOTE: No sample image import — canvas starts blank, user loads their own file
import "./App.css";

type InputMode = "image" | "video";

type Tool = {
  id: string;
  name: string;
  shortcut: string;
  icon: string;
};

// Labels are plain strings loaded from backend/labels.json

type Annotation = {
  id: string;
  class_name: string;
  tool: string;
  color: string;
  label_x: number;
  label_y: number;
  points: number[];
};

type Layer = {
  name: string;
  visible: boolean;
  locked: boolean;
  color: string;
};

type Workspace = {
  project: {
    name: string;
    asset_name: string;
    status: string;
  };
  viewport: {
    zoom: number;
    min_zoom: number;
    max_zoom: number;
    fit_mode: string;
  };
  tools: Tool[];
  active_tool: string;
  annotations: Annotation[];
  layers: Layer[];
};

type MediaAsset = {
  url: string;
  name: string;
  type: InputMode;
  size: number;
  mimeType: string;
};

const defaultWorkspace: Workspace = {
  project: {
    name: "IntelliLabel",
    asset_name: "No file loaded",
    status: "ready",
  },
  viewport: {
    zoom: 100,
    min_zoom: 25,
    max_zoom: 400,
    fit_mode: "fit",
  },
  tools: [
    { id: "select", name: "Select", shortcut: "V", icon: "↖" },
    { id: "bbox", name: "BBox", shortcut: "B", icon: "□" },
    { id: "polygon", name: "Polygon", shortcut: "P", icon: "⬟" },
    { id: "contour", name: "Contour", shortcut: "C", icon: "◌" },
    { id: "cluster", name: "Cluster", shortcut: "M", icon: "✣" },
    { id: "text", name: "Text", shortcut: "T", icon: "T" },
    { id: "brush", name: "Brush", shortcut: "R", icon: "╱" },
    { id: "settings", name: "Settings", shortcut: "", icon: "⚙" },
  ],
  active_tool: "bbox",
  annotations: [],
  layers: [],
};

const iconForTool = (tool: Tool) => {
  const icons: Record<string, string> = {
    pointer: "↖", box: "□", polygon: "⬟", contour: "◌",
    cluster: "✣", text: "T", brush: "╱", gear: "⚙",
  };
  return icons[tool.icon] ?? tool.icon;
};

const toPointString = (points: number[]) => {
  const pairs = [];
  for (let i = 0; i < points.length; i += 2) {
    pairs.push(`${points[i]},${points[i + 1]}`);
  }
  return pairs.join(" ");
};

const formatFileSize = (size: number) => {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
};

const formatTime = (seconds: number) => {
  if (!Number.isFinite(seconds)) return "00:00";
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
};

function App() {
  const videoRef = useRef<HTMLVideoElement | null>(null);
  const imageRef = useRef<HTMLImageElement | null>(null);
  const imageStageRef = useRef<HTMLDivElement | null>(null);
  const labelDropdownRef = useRef<HTMLDivElement | null>(null);

  const [currentView, setCurrentView] = useState<"projectSetup" | "workspace">("projectSetup");
  const [projectName, setProjectName] = useState("");
  const [projectFiles, setProjectFiles] = useState<File[]>([]);
  const [activeProjectId, setActiveProjectId] = useState<string | null>(null);
  const [activeAssetId, setActiveAssetId] = useState<string | null>(null);
  
  const [workspace, setWorkspace] = useState<Workspace>(defaultWorkspace);
  const [activeTool, setActiveTool] = useState(defaultWorkspace.active_tool);
  const [zoom, setZoom] = useState(defaultWorkspace.viewport.zoom);
  const [runtimeStatus, setRuntimeStatus] = useState("Ready — open a file to start annotating");
  const [inputMode, setInputMode] = useState<InputMode>("image");
  const [mediaAsset, setMediaAsset] = useState<MediaAsset | null>(null);
  const [isDraggingMedia, setIsDraggingMedia] = useState(false);
  const [videoTime, setVideoTime] = useState(0);
  const [videoDuration, setVideoDuration] = useState(0);
  const [videoFps, setVideoFps] = useState(30);
  const [isVideoPlaying, setIsVideoPlaying] = useState(false);

  // ── Label state (loaded from backend/labels.json) ─────────────────────────
  const [allLabels, setAllLabels] = useState<string[]>([]);
  const [selectedLabel, setSelectedLabel] = useState<string>("");
  const [labelSearch, setLabelSearch] = useState("");
  const [dropdownOpen, setDropdownOpen] = useState(false);

  // ── BBox drawing state ────────────────────────────────────────────────────
  const [isDrawing, setIsDrawing] = useState(false);
  const [drawStart, setDrawStart] = useState<{ x: number; y: number } | null>(null);
  const [drawCurrent, setDrawCurrent] = useState<{ x: number; y: number } | null>(null);

  // Close dropdown when clicking outside
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (labelDropdownRef.current && !labelDropdownRef.current.contains(e.target as Node)) {
        setDropdownOpen(false);
      }
    };
    document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, []);

  useEffect(() => {
    invoke<string>("greet", { name: "Annotation Operator" })
      .then((res) => setRuntimeStatus(res))
      .catch(() => setRuntimeStatus("Ready — open an image or video to start"));

    // Load workspace (non-critical)
    fetch("http://localhost:8000/api/v1/workspace/demo")
      .then((res) => res.json())
      .then((data: Workspace) => {
        setWorkspace({ ...defaultWorkspace, ...data, annotations: [] });
        setActiveTool(data.active_tool ?? defaultWorkspace.active_tool);
        setZoom(data.viewport?.zoom ?? 100);
      })
      .catch(() => { /* stay with defaultWorkspace silently */ });

    // ── Load labels from backend/labels.json via API ──────────────────────
    fetch("http://localhost:8000/api/v1/projects/labels")
      .then((res) => res.json())
      .then((data: string[]) => {
        setAllLabels(data);
        if (data.length > 0) setSelectedLabel(data[0]);
      })
      .catch(() => {
        // Fallback: show placeholder if backend not running
        setAllLabels(["No labels loaded"]);
      });
  }, []);

  useEffect(() => {
    return () => {
      if (mediaAsset) URL.revokeObjectURL(mediaAsset.url);
    };
  }, [mediaAsset]);

  const labelStats = useMemo(() => {
    const toolCounts = workspace.annotations.reduce<Record<string, number>>((acc, a) => {
      acc[a.tool] = (acc[a.tool] ?? 0) + 1;
      return acc;
    }, {});
    return { total: workspace.annotations.length, toolCounts };
  }, [workspace.annotations]);

  const annotationCounts = useMemo(() => ({
    bbox: labelStats.toolCounts.bbox ?? 0,
    polygon: labelStats.toolCounts.polygon ?? 0,
    contour: labelStats.toolCounts.contour ?? 0,
  }), [labelStats]);

  // Filtered labels based on search input
  const filteredLabels = useMemo(() =>
    allLabels.filter((l) => l.toLowerCase().includes(labelSearch.toLowerCase())),
    [allLabels, labelSearch]);

  
  const handleSelectLabel = useCallback((name: string) => {
    setSelectedLabel(name);
    setLabelSearch("");
    setDropdownOpen(false);

    // Auto-update the most recently created annotation's class_name 
    // and autosave to backend if project is active.
    setWorkspace(prev => {
      const anns = [...prev.annotations];
      if (anns.length > 0) {
        const lastAnn = anns[anns.length - 1];
        lastAnn.class_name = name;
        lastAnn.color = getLabelColor(name);
        
        if (activeProjectId && activeAssetId) {
          fetch(`http://localhost:8000/api/v1/annotations/${activeProjectId}/${activeAssetId}/${lastAnn.id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ label: name })
          }).catch(console.error);
        }
      }
      return { ...prev, annotations: anns };
    });
  }, [activeProjectId, activeAssetId]);


  // ── Label colour palette (deterministic from name) ────────────────────────
  const LABEL_COLORS = ["#2ed4c8", "#5db8f6", "#ef8b35", "#e6dc35", "#31d463", "#a855f7", "#f43f5e", "#fb923c"];
  const getLabelColor = (name: string) => {
    let h = 0;
    for (let i = 0; i < name.length; i++) h = name.charCodeAt(i) + ((h << 5) - h);
    return LABEL_COLORS[Math.abs(h) % LABEL_COLORS.length];
  };

  // ── Get position relative to the rendered image bounds (0-100%) ──────────
  const getImageRelativePos = (e: React.MouseEvent): { x: number; y: number } | null => {
    // Use the actual <img> or <video> element to get its rendered bounds
    const mediaEl: Element | null = imageRef.current ?? videoRef.current;
    if (!mediaEl) return null;
    const rect = mediaEl.getBoundingClientRect();
    const x = Math.max(0, Math.min(100, ((e.clientX - rect.left) / rect.width) * 100));
    const y = Math.max(0, Math.min(100, ((e.clientY - rect.top) / rect.height) * 100));
    return { x, y };
  };

  // ── BBox mouse handlers ───────────────────────────────────────────────────
  const handleStageMouseDown = (e: React.MouseEvent<HTMLDivElement>) => {
    if (activeTool !== "bbox" || !mediaAsset) return;
    e.preventDefault();
    const pos = getImageRelativePos(e);
    if (!pos) return;
    setIsDrawing(true);
    setDrawStart(pos);
    setDrawCurrent(pos);
  };

  const handleStageMouseMove = (e: React.MouseEvent<HTMLDivElement>) => {
    if (!isDrawing) return;
    const pos = getImageRelativePos(e);
    if (pos) setDrawCurrent(pos);
  };

  const handleStageMouseUp = () => {
    if (!isDrawing || !drawStart || !drawCurrent) return;
    setIsDrawing(false);

    const x1 = Math.min(drawStart.x, drawCurrent.x);
    const y1 = Math.min(drawStart.y, drawCurrent.y);
    const x2 = Math.max(drawStart.x, drawCurrent.x);
    const y2 = Math.max(drawStart.y, drawCurrent.y);

    // Ignore tiny accidental clicks
    if (x2 - x1 < 0.5 || y2 - y1 < 0.5) {
      setDrawStart(null); setDrawCurrent(null); return;
    }

    const color = getLabelColor(selectedLabel || "default");
    
    const newAnn: Annotation = {
      id: crypto.randomUUID(),
      class_name: selectedLabel || "unlabelled",
      tool: "bbox",
      color,
      label_x: x1,
      label_y: y1,
      points: [x1, y1, x2, y1, x2, y2, x1, y2],
    };

    setWorkspace((prev) => ({ ...prev, annotations: [...prev.annotations, newAnn] }));
    setDrawStart(null);
    setDrawCurrent(null);
    setRuntimeStatus(`BBox “${newAnn.class_name}” added — ${workspace.annotations.length + 1} total`);

    if (activeProjectId && activeAssetId) {
      fetch(`http://localhost:8000/api/v1/annotations/${activeProjectId}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id: newAnn.id,
          asset_id: activeAssetId,
          label: selectedLabel || "unlabelled",
          tool: "bbox",
          data: { points: newAnn.points },
          frame_index: mediaAsset?.type === "video" ? Math.floor(videoTime * videoFps) : -1
        })
      }).catch(console.error);
    }
  };

  const handleStageMouseLeave = () => {
    if (isDrawing) {
      setIsDrawing(false);
      setDrawStart(null);
      setDrawCurrent(null);
    }
  };

  const currentTool = workspace.tools.find((t) => t.id === activeTool);
  const acceptedMedia = inputMode === "image" ? "image/*" : "video/*";
  const displayedAssetName = mediaAsset?.name ?? "No file loaded";
  const currentFrame = mediaAsset?.type === "video" ? Math.max(1, Math.floor(videoTime * videoFps) + 1) : 1;
  const totalFrames = mediaAsset?.type === "video" && videoDuration > 0
    ? Math.max(1, Math.floor(videoDuration * videoFps)) : 1;

  const loadMediaFile = (file: File) => {
    const detectedType: InputMode | null = file.type.startsWith("video/")
      ? "video" : file.type.startsWith("image/") ? "image" : null;
    if (!detectedType) {
      setRuntimeStatus("Unsupported file — choose an image or video");
      return;
    }
    const objectUrl = URL.createObjectURL(file);
    setMediaAsset((curr) => {
      if (curr) URL.revokeObjectURL(curr.url);
      return { url: objectUrl, name: file.name, type: detectedType, size: file.size, mimeType: file.type };
    });
    setInputMode(detectedType);
    setVideoTime(0);
    setVideoDuration(0);
    setIsVideoPlaying(false);
    setRuntimeStatus(`${detectedType === "image" ? "Image" : "Video"} loaded — select a tool and start annotating`);
  };

  const handleMediaInput = (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) loadMediaFile(file);
    e.target.value = "";
  };

  const handleDrop = (e: DragEvent<HTMLLabelElement>) => {
    e.preventDefault();
    setIsDraggingMedia(false);
    const file = e.dataTransfer.files[0];
    if (file) loadMediaFile(file);
  };

  const handleVideoMetadata = () => {
    const v = videoRef.current;
    if (!v) return;
    setVideoDuration(Number.isFinite(v.duration) ? v.duration : 0);
    setVideoTime(v.currentTime);
  };

  const seekVideoFrame = (dir: -1 | 1) => {
    const v = videoRef.current;
    if (!v) return;
    v.pause();
    const next = Math.min(Math.max(v.currentTime + dir / videoFps, 0), v.duration || 0);
    v.currentTime = next;
    setVideoTime(next);
    setIsVideoPlaying(false);
  };

  const toggleVideoPlayback = () => {
    const v = videoRef.current;
    if (!v) return;
    if (v.paused) { void v.play(); setIsVideoPlaying(true); }
    else { v.pause(); setIsVideoPlaying(false); }
  };


  if (currentView === "projectSetup") {
    const handleCreateProject = async () => {
      if (!projectName) return;
      try {
        const pRes = await fetch("http://localhost:8000/api/v1/projects/", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: projectName, annotation_type: "video" })
        });
        const pData = await pRes.json();
        const projectId = pData.id;
        setActiveProjectId(projectId);

        if (projectFiles.length > 0) {
          const formData = new FormData();
          projectFiles.forEach(f => formData.append("files", f));
          const aRes = await fetch(`http://localhost:8000/api/v1/assets/upload/${projectId}`, {
            method: "POST",
            body: formData
          });
          const aData = await aRes.json();
          if (aData.length > 0) {
            setActiveAssetId(aData[0].id);
            // Load the first one automatically
            const file = projectFiles[0];
            const objectUrl = URL.createObjectURL(file);
            const detectedType = file.type.startsWith("video/") ? "video" : "image";
            setMediaAsset({ url: objectUrl, name: file.name, type: detectedType, size: file.size, mimeType: file.type });
            setInputMode(detectedType);
          }
        }
        setWorkspace(prev => ({ ...prev, project: { ...prev.project, name: projectName } }));
        setCurrentView("workspace");
      } catch (err) {
        console.error("Failed to create project", err);
      }
    };
    return (
      <div className="project-setup-screen" style={{ padding: "40px", color: "white" }}>
        <h1>Create New Project</h1>
        <div style={{ marginBottom: "20px" }}>
          <label>Project Name: </label>
          <input type="text" value={projectName} onChange={e => setProjectName(e.target.value)} style={{ padding: "8px", marginLeft: "10px" }} />
        </div>
        <div style={{ marginBottom: "20px" }}>
          <label>Select Files (Videos/Images): </label>
          <input type="file" multiple accept="image/*,video/*" onChange={e => setProjectFiles(Array.from(e.target.files || []))} />
        </div>
        <button className="submit-button" onClick={handleCreateProject} style={{ padding: "10px 20px" }}>Create and Start Labeling</button>
      </div>
    );
  }

  return (
    <main className="app-shell">
      {/* ── Top Bar ── */}
      <header className="topbar">
        <div className="window-controls" aria-hidden="true">
          <span /><span /><span />
        </div>
        <button className="project-chip" type="button">
          <span className="folder-icon">□</span>
          IntelliLabel
          <span>⌄</span>
        </button>
        <nav className="breadcrumb" aria-label="Asset path">
          <span>{mediaAsset?.type === "video" ? "Videos" : "Images"}</span>
          <span>›</span>
          <strong>{displayedAssetName}</strong>
        </nav>
        <div className="topbar-actions" aria-label="Application actions">
          <span className={`status-badge status-${workspace.project.status}`}>
            {mediaAsset ? "annotating" : "ready"}
          </span>
          <button title="Profile" type="button">◉</button>
        </div>
      </header>

      {/* ── Main workspace ── */}
      <section className="workspace-grid">
        {/* Left panel */}
        <aside className="left-panel" aria-label="Project explorer and tools">
          <section className="panel-section input-panel">
            <h2>Open File</h2>
            <div className="mode-toggle" role="tablist" aria-label="Input method">
              <button
                aria-selected={inputMode === "image"}
                className={inputMode === "image" ? "selected" : ""}
                onClick={() => setInputMode("image")}
                role="tab" type="button"
              >🖼 Image</button>
              <button
                aria-selected={inputMode === "video"}
                className={inputMode === "video" ? "selected" : ""}
                onClick={() => setInputMode("video")}
                role="tab" type="button"
              >🎬 Video</button>
            </div>
            <label
              className={isDraggingMedia ? "media-dropzone dragging" : "media-dropzone"}
              onDragOver={(e) => { e.preventDefault(); setIsDraggingMedia(true); }}
              onDragLeave={() => setIsDraggingMedia(false)}
              onDrop={handleDrop}
            >
              <input accept={acceptedMedia} onChange={handleMediaInput} type="file" />
              <div className="dropzone-icon">{inputMode === "image" ? "🖼" : "🎬"}</div>
              <span>{mediaAsset ? "Change file" : `Click or drop ${inputMode}`}</span>
              {mediaAsset && <strong>{displayedAssetName}</strong>}
              {!mediaAsset && <em>No file loaded yet</em>}
            </label>
            {mediaAsset && (
              <dl className="media-meta">
                <div><dt>Type</dt><dd>{mediaAsset.mimeType}</dd></div>
                <div><dt>Size</dt><dd>{formatFileSize(mediaAsset.size)}</dd></div>
              </dl>
            )}
          </section>

          <section className="panel-section tool-palette">
            <h2>Tool Palette</h2>
            {workspace.tools.slice(0, 7).map((tool) => (
              <button
                className={tool.id === activeTool ? "palette-row active" : "palette-row"}
                key={tool.id}
                onClick={() => setActiveTool(tool.id)}
                type="button"
                title={`${tool.name} [${tool.shortcut}]`}
              >
                <span>{iconForTool(tool)}</span>
                <strong>{tool.name}</strong>
                <kbd>{tool.shortcut}</kbd>
              </button>
            ))}
          </section>

          <section className="panel-section explorer-section">
            <h2>Label Stats</h2>
            <div className="stat-total">
              <span>Total labels</span>
              <strong>{labelStats.total}</strong>
            </div>
            <div className="tool-stats" aria-label="Tool statistics">
              <span>BBox · {annotationCounts.bbox}</span>
              <span>Polygon · {annotationCounts.polygon}</span>
              <span>Contour · {annotationCounts.contour}</span>
            </div>
          </section>
        </aside>

        {/* Center canvas */}
        <section className="center-panel" aria-label="Annotation workspace">
          <div className="canvas-toolbar">
            <div className="active-badge">
              <strong>{annotationCounts.bbox} BBoxes</strong>
              <span>{annotationCounts.polygon} Polygons</span>
              <span>{annotationCounts.contour} Contours</span>
            </div>
            <div className="zoom-control">
              <label htmlFor="zoom-control">Zoom {zoom}%</label>
              <input
                id="zoom-control"
                max={workspace.viewport.max_zoom}
                min={workspace.viewport.min_zoom}
                onChange={(e) => setZoom(Number(e.target.value))}
                type="range"
                value={zoom}
              />
            </div>
          </div>

          <div
            className="image-stage"
            ref={imageStageRef}
            style={{
              "--zoom-scale": String(zoom / 100),
              cursor: mediaAsset && activeTool === "bbox" ? "crosshair" : "default",
            } as CSSProperties}
            onMouseDown={handleStageMouseDown}
            onMouseMove={handleStageMouseMove}
            onMouseUp={handleStageMouseUp}
            onMouseLeave={handleStageMouseLeave}
          >
            {/* ── No media loaded: show blank prompt ── */}
            {!mediaAsset && (
              <label className="blank-canvas-prompt" onDragOver={(e) => { e.preventDefault(); setIsDraggingMedia(true); }} onDragLeave={() => setIsDraggingMedia(false)} onDrop={handleDrop}>
                <input accept="image/*,video/*" onChange={handleMediaInput} type="file" />
                <div className="blank-icon">🗂</div>
                <p>No file loaded</p>
                <em>Click here or drag &amp; drop an image or video<br />to start annotating</em>
              </label>
            )}

            {/* ── Video ── */}
            {mediaAsset?.type === "video" && (
              <video
                ref={videoRef}
                muted
                onLoadedMetadata={handleVideoMetadata}
                onPause={() => setIsVideoPlaying(false)}
                onPlay={() => setIsVideoPlaying(true)}
                onTimeUpdate={(e) => setVideoTime(e.currentTarget.currentTime)}
                playsInline
                preload="metadata"
                src={mediaAsset.url}
                title={mediaAsset.name}
                style={{ pointerEvents: activeTool === "bbox" ? "none" : "auto" }}
              />
            )}

            {/* ── Image ── */}
            {mediaAsset?.type === "image" && (
              <img
                ref={imageRef}
                src={mediaAsset.url}
                alt={displayedAssetName}
                style={{ pointerEvents: "none" }}
              />
            )}

            {/* ── Annotation Overlay + live BBox preview ── */}
            {mediaAsset && (
              <svg className="annotation-overlay" viewBox="0 0 100 100" preserveAspectRatio="none">
                {/* Committed annotations */}
                {workspace.annotations.map((ann) => (
                  <g className={`annotation-shape ${ann.tool}`} key={`${ann.class_name}-${ann.id}`}>
                    <polygon
                      points={toPointString(ann.points)}
                      style={{ "--annotation-color": ann.color } as CSSProperties}
                    />
                  </g>
                ))}

                {/* Live preview rect while drawing */}
                {isDrawing && drawStart && drawCurrent && (() => {
                  const px = Math.min(drawStart.x, drawCurrent.x);
                  const py = Math.min(drawStart.y, drawCurrent.y);
                  const pw = Math.abs(drawCurrent.x - drawStart.x);
                  const ph = Math.abs(drawCurrent.y - drawStart.y);
                  const pc = getLabelColor(selectedLabel || "default");
                  return (
                    <rect
                      x={px} y={py} width={pw} height={ph}
                      fill={`${pc}30`}
                      stroke={pc}
                      strokeWidth="0.6"
                      strokeDasharray="3 1.5"
                      style={{ "--annotation-color": pc } as CSSProperties}
                    />
                  );
                })()}
              </svg>
            )}
            {mediaAsset && workspace.annotations.map((ann) => (
              <span
                className="annotation-label"
                key={`${ann.id}-label`}
                style={{
                  "--annotation-color": ann.color,
                  left: `${ann.label_x}%`,
                  top: `${ann.label_y}%`,
                } as CSSProperties}
              >
                {ann.class_name}
              </span>
            ))}
          </div>

          {/* Timeline / playback */}
          <section className="timeline-panel" aria-label="Video frame controls">
            <div className="frame-strip">
              <div>
                <span>Frame</span>
                <strong>{currentFrame} / {totalFrames}</strong>
              </div>
              <div>
                <span>Time</span>
                <strong>{formatTime(videoTime)} / {formatTime(videoDuration)}</strong>
              </div>
              <label htmlFor="fps-control">
                FPS
                <input
                  id="fps-control"
                  max={120} min={1}
                  onChange={(e) => setVideoFps(Number(e.target.value))}
                  type="number"
                  value={videoFps}
                />
              </label>
            </div>
            <div className="frame-buttons">
              <button disabled={mediaAsset?.type !== "video"} onClick={() => seekVideoFrame(-1)} type="button">← Prev</button>
              <button disabled={mediaAsset?.type !== "video"} onClick={toggleVideoPlayback} type="button">
                {isVideoPlaying ? "⏸ Pause" : "▶ Play"}
              </button>
              <button disabled={mediaAsset?.type !== "video"} onClick={() => seekVideoFrame(1)} type="button">Next →</button>
            </div>
          </section>
        </section>

        {/* Right panel */}
        <aside className="right-panel" aria-label="Labels and annotation details">
          <section className="panel-section labels-panel">
            <h2>Labels (Classes)</h2>

            {/* ── Search + Dropdown ── */}
            <div className="label-selector" ref={labelDropdownRef}>
              {/* Selected pill */}
              <button
                className="label-selected-pill"
                type="button"
                onClick={() => setDropdownOpen((o) => !o)}
                aria-haspopup="listbox"
                aria-expanded={dropdownOpen}
                id="label-selector-btn"
              >
                <span className="class-swatch" style={{ background: selectedLabel ? "var(--accent)" : "var(--txt-muted)" }} />
                <span className="label-pill-name">{selectedLabel || "Select label…"}</span>
                <span className="label-chevron">{dropdownOpen ? "▲" : "▼"}</span>
              </button>

              {/* Dropdown panel */}
              {dropdownOpen && (
                <div className="label-dropdown" role="listbox" aria-label="Label options">
                  {/* Search bar */}
                  <div className="label-search-wrap">
                    <span className="label-search-icon">🔍</span>
                    <input
                      autoFocus
                      className="label-search-input"
                      id="label-search"
                      onChange={(e) => setLabelSearch(e.target.value)}
                      placeholder="Search labels…"
                      type="text"
                      value={labelSearch}
                    />
                    {labelSearch && (
                      <button
                        className="label-search-clear"
                        type="button"
                        onClick={() => setLabelSearch("")}
                        aria-label="Clear search"
                      >✕</button>
                    )}
                  </div>

                  {/* Label list */}
                  <ul className="label-list" role="presentation">
                    {filteredLabels.length === 0 ? (
                      <li className="label-empty">No labels match</li>
                    ) : filteredLabels.map((name) => (
                      <li key={name} role="option" aria-selected={name === selectedLabel}>
                        <button
                          className={name === selectedLabel ? "label-option active" : "label-option"}
                          type="button"
                          onClick={() => handleSelectLabel(name)}
                        >
                          <span className="class-swatch" style={{ background: name === selectedLabel ? "var(--accent)" : "var(--txt-muted)" }} />
                          <span>{name}</span>
                          {name === selectedLabel && <span className="label-check">✓</span>}
                        </button>
                      </li>
                    ))}
                  </ul>

                  {/* Count hint */}
                  <div className="label-count-hint">
                    {filteredLabels.length} of {allLabels.length} labels
                  </div>
                </div>
              )}
            </div>
          </section>

          <section className="panel-section settings-panel">
            <h2>Annotation Details</h2>
            <dl className="details-list">
              <div><dt>Class</dt><dd>{selectedLabel || "—"}</dd></div>
              <div><dt>Tool</dt><dd>{currentTool?.name ?? "Select"}</dd></div>
              <div><dt>Frame</dt><dd>{currentFrame} / {totalFrames}</dd></div>
              <div><dt>File</dt><dd title={displayedAssetName}>{mediaAsset ? "✓ Loaded" : "Not loaded"}</dd></div>
            </dl>
            <label className="toggle-row">
              Truncated
              <input type="checkbox" />
            </label>
            <label className="toggle-row">
              Occluded
              <input defaultChecked type="checkbox" />
            </label>
          </section>

          <section className="panel-section layers-panel">
            <h2>Layers</h2>
            {workspace.layers.length === 0 ? (
              <p className="empty-hint">No annotations yet</p>
            ) : workspace.layers.map((layer) => (
              <div className="layer-row" key={layer.name}>
                <span className="layer-dot" style={{ background: layer.color }} />
                <span>{layer.name}</span>
                <button title="Toggle visibility" type="button">{layer.visible ? "◉" : "○"}</button>
                <button title="Lock layer" type="button">{layer.locked ? "◆" : "◇"}</button>
              </div>
            ))}
          </section>

          <section className="panel-section actions-panel">
            <h2>Actions</h2>
            <div className="action-grid">
              <button type="button">Undo <span>Ctrl+Z</span></button>
              <button type="button">Redo <span>Ctrl+Y</span></button>
              <button type="button">Skip <span>S</span></button>
              <button type="button">Save <span>Ctrl+S</span></button>
            </div>
            <button className="submit-button" type="button" disabled={!mediaAsset}>
              Submit <span>Enter</span>
            </button>
          </section>
        </aside>
      </section>

      {/* Status bar */}
      <footer className="statusbar">
        <span>{new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}</span>
        <span>{runtimeStatus}</span>
        <span>Asset: {displayedAssetName}</span>
        <span>Frame: {currentFrame}/{totalFrames}</span>
      </footer>
    </main>
  );
}

export default App;
