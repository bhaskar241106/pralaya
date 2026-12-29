import { lazy, Suspense, useEffect, useRef, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  CloudRain,
  Cpu,
  Download,
  FastForward,
  Globe2,
  Mic,
  ShieldCheck,
} from "lucide-react";
import {
  COSMOS_CHAPTERS,
  formatScaleReadout,
  getActiveChapter,
} from "../components/cosmos/cameraTimeline";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { apiClient } from "../services/api";
import type { PublicTelemetryResponse, UserProfile } from "../types/contracts";

// Lazy-load DiveGlobe (curved 8K Earth → cloud puff dive → real 3D AP terrain on sphere)
const DiveGlobe = lazy(() => import("../components/cosmos/DiveGlobe"));

interface LandingPageProps {
  user: UserProfile | null;
  activeIncidentLabel?: string | null;
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
}

const CASCADE_STEPS = [
  "Cyclone & Cloudburst",
  "Canal & River Surge",
  "Urban Drainage Lock",
  "Arterial Road Closure",
  "Hospital & Power Isolation",
];

const SWARM_CAPABILITIES = [
  "Cyclone Track",
  "Coastal Surge",
  "Water & Canals",
  "Urban Drainage",
  "Roads & OSRM",
  "Public Safety",
  "Health & EMS",
  "132kV Energy",
  "Cascade BFS",
  "Dijkstra Planner",
  "SHA-256 Gate",
  "Human Approval",
];

export function LandingPage({
  user,
  activeIncidentLabel,
  onNavigate,
  onLogout,
}: LandingPageProps) {
  const [telemetry, setTelemetry] = useState<PublicTelemetryResponse | null>(null);

  // Scroll progress lives strictly in a ref — NEVER React state
  const progressRef = useRef(0);
  const rootRef = useRef<HTMLDivElement | null>(null);
  const trackFillRef = useRef<HTMLDivElement | null>(null);
  const hudKickerRef = useRef<HTMLSpanElement | null>(null);
  const hudValueRef = useRef<HTMLElement | null>(null);
  const hudSubRef = useRef<HTMLSpanElement | null>(null);
  const dotBtnRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const lastChapterIdRef = useRef<string>("galaxy");
  const sectorLabelRef = useRef<string>("LIVE SECTOR");

  useEffect(() => {
    const onScroll = () => {
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      progressRef.current =
        docHeight <= 0 ? 0 : Math.min(1, Math.max(0, window.scrollY / docHeight));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Direct DOM updater called inside CosmosCanvas rAF loop (zero React re-renders)
  const handleFrameUpdate = (p: number, skyLightness: number) => {
    if (trackFillRef.current) {
      trackFillRef.current.style.height = `${Math.round(p * 100)}%`;
    }

    const scale = formatScaleReadout(p);
    if (hudKickerRef.current) hudKickerRef.current.textContent = scale.kicker;
    if (hudValueRef.current) hudValueRef.current.textContent = scale.value;
    if (hudSubRef.current) {
      hudSubRef.current.textContent = `${scale.stageLabel} · ${sectorLabelRef.current}`;
    }

    const active = getActiveChapter(p);
    if (active.id !== lastChapterIdRef.current) {
      lastChapterIdRef.current = active.id;
      dotBtnRefs.current.forEach((btn, idx) => {
        if (!btn) return;
        const isActive = COSMOS_CHAPTERS[idx]?.id === active.id;
        btn.classList.toggle("active", isActive);
      });
    }

    if (rootRef.current) {
      rootRef.current.classList.toggle("cosmos-light", skyLightness > 0.55);
    }
  };

  // Resolve real-time client GPS first (with fast 600ms GeoIP head-start if GPS delays)
  useEffect(() => {
    let cancelled = false;
    let gpsResolved = false;
    const fetchLive = (lat?: number, lon?: number) => {
      apiClient
        .getPublicTelemetry(lat, lon)
        .then((res) => {
          if (!cancelled && (!gpsResolved || lat !== undefined)) {
            setTelemetry(res);
            sectorLabelRef.current = res.sector.label.toUpperCase();
            try {
              sessionStorage.setItem(
                "pralaya_live_sector",
                JSON.stringify({
                  lat: res.sector.latitude,
                  lon: res.sector.longitude,
                  label: res.sector.label,
                  source: res.sector.source,
                })
              );
            } catch {
              // ignore storage errors
            }
          }
        })
        .catch(() => {
          // Offline-resilient HUD
        });
    };

    if (navigator.geolocation) {
      const quickTimer = setTimeout(() => {
        if (!gpsResolved && !cancelled) fetchLive();
      }, 600);
      navigator.geolocation.getCurrentPosition(
        (pos) => {
          gpsResolved = true;
          clearTimeout(quickTimer);
          fetchLive(
            Number(pos.coords.latitude.toFixed(4)),
            Number(pos.coords.longitude.toFixed(4))
          );
        },
        () => {
          clearTimeout(quickTimer);
          if (!gpsResolved) fetchLive();
        },
        { timeout: 2500 }
      );
      return () => {
        cancelled = true;
        clearTimeout(quickTimer);
      };
    }
    fetchLive();

    return () => {
      cancelled = true;
    };
  }, []);

  const jumpToChapter = (fraction: number) => {
    const docHeight = document.documentElement.scrollHeight - window.innerHeight;
    window.scrollTo({ top: Math.round(docHeight * fraction), behavior: "smooth" });
  };

  const sector = telemetry?.sector;
  const pw = telemetry?.point_weather;

  return (
    <div ref={rootRef} className="landing-root cosmos-dark">
      {/* Unified Single-Canvas Cinematic Backdrop */}
      <div className="globe-backdrop cosmos-backdrop">
        <Suspense fallback={<div className="globe-stage" />}>
          <DiveGlobe
            progressRef={progressRef}
            lat={sector?.latitude}
            lon={sector?.longitude}
            onFrameUpdate={handleFrameUpdate}
          />
        </Suspense>
        <div className="hero-shade cosmos-shade" />
      </div>

      {/* Unified Floating Frosted Pill Bar */}
      <TopBarNav
        activeView="landing"
        user={user}
        activeIncidentLabel={activeIncidentLabel}
        variant="floating"
        onNavigate={onNavigate}
        onLogout={onLogout}
      />

      {/* Right Chapter Rail: Galaxy → Solar System → Earth → India → Andhra → Deploy */}
      <aside className="chapter-rail" aria-label="Story Chapters">
        <div className="chapter-track">
          <div ref={trackFillRef} className="chapter-track-fill" style={{ height: "0%" }} />
        </div>
        <div className="chapter-dots">
          {COSMOS_CHAPTERS.map((ch, i) => (
            <button
              key={ch.id}
              ref={(el) => {
                dotBtnRefs.current[i] = el;
              }}
              type="button"
              className={`chapter-dot-btn ${i === 0 ? "active" : ""}`}
              onClick={() => jumpToChapter(ch.holdProgress)}
            >
              <span className="chapter-dot-label">
                {ch.index} {ch.label}
              </span>
              <span className="chapter-dot" />
            </button>
          ))}
        </div>
      </aside>

      {/* Bottom Real-Time Telemetry HUD (scale updates directly via ref) */}
      <footer className="hero-hud" aria-label="Cosmic Telemetry HUD">
        <div className="hud-metric">
          <span ref={hudKickerRef} className="hud-kicker">
            GALACTIC SCALE
          </span>
          <strong ref={hudValueRef} className="hud-value">
            52,000 ly
          </strong>
          <span ref={hudSubRef} className="hud-sub">
            MILKY WAY · ORION ARM · LIVE SECTOR
          </span>
        </div>

        <div className="hud-metric hud-right">
          <span className="hud-kicker">LIVE SENSOR TELEMETRY</span>
          <strong className="hud-value">
            <CloudRain size={13} />{" "}
            {telemetry && pw
              ? `${sector?.label || "Live Sector"} · ${pw.temperature_c}°C · ${pw.wind_speed_kmh} km/h`
              : "Connecting Live Weather..."}
          </strong>
          <span className="hud-sub">
            {telemetry
              ? `${telemetry.live_hazards_count} Global Alerts · ${
                  telemetry.ollama.available ? "Ollama qwen3:8b Ready" : "Hybrid Cloud Ready"
                }`
              : "Open-Meteo · USGS · GDACS · OSM Live"}
          </span>
        </div>
      </footer>

      {/* Scroll Story Chapters (6 continuous beats) */}
      <main className="landing-story cosmos-story">
        {/* 01 · GALAXY (0.00–0.18) */}
        <section className="story-beat hero-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">
              VOICE-FIRST MULTI-HAZARD INTELLIGENCE · REAL-TIME SWARM
            </span>
            <h1 className="beat-h1">
              One spoken report.
              <br />
              Twelve specialist agents.
            </h1>
            <p className="beat-copy">
              Speak naturally in Telugu, English, or Tenglish — zero keyboard required.
              PRALAYA-X fuses live weather, OpenStreetMap hospitals, and BFS cascade graphs
              for whichever sector you speak from in seconds.
            </p>
            <div className="beat-cta-row">
              <button
                type="button"
                className="cta-hero-primary"
                onClick={() => onNavigate("voice")}
              >
                <Mic size={17} /> Speak Hazard
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={() => jumpToChapter(0.99)}
              >
                <FastForward size={15} /> Skip intro
              </button>
              <button
                type="button"
                className="cta-hero-ghost"
                onClick={() => onNavigate("console")}
              >
                <Globe2 size={16} /> Command Map
              </button>
            </div>
            <div className="scroll-cue">
              <ArrowDown size={14} /> Scroll to fly from the Milky Way straight into Andhra Pradesh
            </div>
          </div>
        </section>

        {/* 02 · SOLAR SYSTEM (0.18–0.38) */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 02 · THE COMPOUND THREAT</span>
            <h2 className="beat-h2">
              Disasters fail through cascading links, never isolated alerts.
            </h2>
            <p className="beat-copy">
              Across river corridors and coastal districts, one cloudburst or surge triggers
              canal overflow, underpass inundation, ambulance isolation, and 132kV substation
              trips across separate government departments.
            </p>
            <div className="stat-trio">
              <div className="stat-box">
                <strong>1,053 km</strong>
                <span>Coastal & Basin Corridor</span>
              </div>
              <div className="stat-box">
                <strong>12</strong>
                <span>Specialist Capabilities</span>
              </div>
              <div className="stat-box">
                <strong>Hybrid</strong>
                <span>Cloud + Local Qwen3 8B</span>
              </div>
            </div>
          </div>
        </section>

        {/* 03 · EARTH (0.38–0.58) */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 03 · CASCADE TOPOLOGY</span>
            <h2 className="beat-h2">
              Live BFS dependency graph + OSRM Dijkstra routing before roads go under.
            </h2>
            <p className="beat-copy">
              The swarm intersects live Open-Meteo precipitation and OpenStreetMap
              facilities around your spoken or GPS location, walking multi-hop chains and
              computing passable emergency bypasses automatically.
            </p>
            <div className="cascade-chain-list">
              {CASCADE_STEPS.map((step, i) => (
                <div key={step} className="cascade-chain-step">
                  <span className="step-idx">0{i + 1}</span>
                  <span>{step}</span>
                  {i < CASCADE_STEPS.length - 1 && <ArrowRight size={13} />}
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* 04 · INDIA (0.58–0.74) */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 04 · HYBRID VOICE SWARM</span>
            <h2 className="beat-h2">
              Pure voice in. Online speed, offline local resilience.
            </h2>
            <p className="beat-copy">
              Speaks and understands Telugu, English, and Tenglish using Sarvam Saaras /
              Bulbul and Groq cloud LLMs, failing over automatically to local faster-whisper
              and Qwen3 8B when connectivity drops.
            </p>
            <div className="cap-chip-grid">
              {SWARM_CAPABILITIES.map((cap) => (
                <span key={cap} className="cap-chip">
                  <Cpu size={11} /> {cap}
                </span>
              ))}
            </div>
          </div>
        </section>

        {/* 05 · ANDHRA PRADESH (0.74–0.92) */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 05 · ANDHRA PRADESH RELIEF</span>
            <h2 className="beat-h2">
              Coastline, Eastern Ghats, and Krishna–Godavari deltas in live context.
            </h2>
            <p className="beat-copy">
              From Visakhapatnam and Kakinada to Vijayawada / Amaravati and your live GPS
              pin, every hazard event lights up the cascading dependency chain node by node
              so officials see downstream hospital and power exposure before acting.
            </p>
            <div className="stat-trio">
              <div className="stat-box">
                <strong>4+ Pins</strong>
                <span>Vizag · Kakinada · NTR · You</span>
              </div>
              <div className="stat-box">
                <strong>BFS</strong>
                <span>5-Hop Cascade Chain</span>
              </div>
              <div className="stat-box">
                <strong>OSRM</strong>
                <span>Live Bypass Routes</span>
              </div>
            </div>
          </div>
        </section>

        {/* 06 · DEPLOY (0.92–1.00) */}
        <section className="story-beat hero-beat">
          <div className="beat-card hero-sheet final-cta-card">
            <span className="beat-eyebrow">
              <ShieldCheck size={13} /> HUMAN-APPROVED · ZERO-KEYBOARD READY
            </span>
            <h2 className="beat-h2">
              Speak directly to the Swarm, or jump into the Live Command Map.
            </h2>
            <p className="beat-copy">
              Every spoken report resolves your real-time GPS or named city, creates an
              immutable incident record synced across <strong>Voice Agent</strong> and{" "}
              <strong>Command Map</strong>, or runs standalone via the{" "}
              <strong>Desktop Voice Agent</strong>.
            </p>
            <div className="beat-cta-row">
              <button
                type="button"
                className="cta-hero-primary"
                onClick={() => onNavigate("voice")}
              >
                <Mic size={17} /> Open Hands-Free Voice Agent
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={() => (window.location.href = apiClient.getDesktopAgentDownloadUrl())}
              >
                <Download size={16} /> Desktop Agent (.zip)
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={() => (window.location.href = apiClient.getMobileApkDownloadUrl())}
              >
                <Download size={16} /> Mobile Field APK
              </button>
              <button
                type="button"
                className="cta-hero-ghost"
                onClick={() => onNavigate("console")}
              >
                <Globe2 size={16} /> HQ Command Map
              </button>
            </div>
            <p className="cosmos-credits">
              Credits: Solar System Scope 8K/2K textures (CC BY 4.0) · Sentinel-2 cloudless
              satellite tiles (EOX / ESA) · AWS Terrarium DEM elevation tiles
              (SRTM/GMTED/ETOPO1) · OpenStreetMap.
            </p>
          </div>
        </section>
      </main>
    </div>
  );
}
