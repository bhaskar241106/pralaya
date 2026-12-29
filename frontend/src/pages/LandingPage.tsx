import { useEffect, useState } from "react";
import {
  ArrowDown,
  ArrowRight,
  CloudRain,
  Cpu,
  Download,
  Globe2,
  Mic,
  ShieldCheck,
} from "lucide-react";
import { GlobeCanvas } from "../components/GlobeCanvas";
import { TopBarNav, type AppView } from "../components/TopBarNav";
import { apiClient } from "../services/api";
import type { PublicTelemetryResponse, UserProfile } from "../types/contracts";

interface LandingPageProps {
  user: UserProfile | null;
  activeIncidentLabel?: string | null;
  onNavigate: (view: AppView) => void;
  onLogout?: () => void;
}

const CHAPTERS = [
  { id: "orbit", label: "01 Orbit", progress: 0.0 },
  { id: "threat", label: "02 Coastline", progress: 0.25 },
  { id: "cascade", label: "03 Cascades", progress: 0.52 },
  { id: "swarm", label: "04 Voice Swarm", progress: 0.78 },
  { id: "launch", label: "05 Deploy", progress: 0.98 },
];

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
  const [scrollProgress, setScrollProgress] = useState(0);
  const [telemetry, setTelemetry] = useState<PublicTelemetryResponse | null>(null);

  useEffect(() => {
    const onScroll = () => {
      const docHeight = document.documentElement.scrollHeight - window.innerHeight;
      if (docHeight <= 0) {
        setScrollProgress(0);
        return;
      }
      setScrollProgress(Math.min(1, Math.max(0, window.scrollY / docHeight)));
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  // Resolve real-time client GPS first, falling back seamlessly to live GeoIP + Open-Meteo telemetry
  useEffect(() => {
    let cancelled = false;
    const fetchLive = (lat?: number, lon?: number) => {
      apiClient
        .getPublicTelemetry(lat, lon)
        .then((res) => {
          if (!cancelled) setTelemetry(res);
        })
        .catch(() => {
          // Offline-resilient HUD
        });
    };

    if (navigator.geolocation) {
      navigator.geolocation.getCurrentPosition(
        (pos) =>
          fetchLive(
            Number(pos.coords.latitude.toFixed(4)),
            Number(pos.coords.longitude.toFixed(4))
          ),
        () => fetchLive(),
        { timeout: 2500 }
      );
    } else {
      fetchLive();
    }

    return () => {
      cancelled = true;
    };
  }, []);

  const jumpToChapter = (fraction: number) => {
    const docHeight = document.documentElement.scrollHeight - window.innerHeight;
    window.scrollTo({ top: Math.round(docHeight * fraction), behavior: "smooth" });
  };

  const altitudeKm = Math.round(
    4200 - Math.min(scrollProgress * 1.15, 1) * 3940
  );
  const sector = telemetry?.sector;
  const pw = telemetry?.point_weather;
  const activeChapterIdx = CHAPTERS.reduce(
    (best, ch, idx) =>
      Math.abs(scrollProgress - ch.progress) < Math.abs(scrollProgress - CHAPTERS[best].progress)
        ? idx
        : best,
    0
  );

  return (
    <div className="landing-root">
      {/* Full-Screen 3D Orbital Earth Stage (No Heavy Veil Over Continent) */}
      <div className="globe-backdrop">
        <GlobeCanvas
          scrollProgress={scrollProgress}
          focusLat={sector?.latitude}
          focusLon={sector?.longitude}
        />
        <div className="hero-shade" />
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

      {/* Right Chapter Dots & Orbital Rail */}
      <aside className="chapter-rail" aria-label="Story Chapters">
        <div className="chapter-track">
          <div
            className="chapter-track-fill"
            style={{ height: `${Math.round(scrollProgress * 100)}%` }}
          />
        </div>
        <div className="chapter-dots">
          {CHAPTERS.map((ch, i) => (
            <button
              key={ch.id}
              type="button"
              className={`chapter-dot-btn ${i === activeChapterIdx ? "active" : ""}`}
              onClick={() => jumpToChapter(ch.progress)}
            >
              <span className="chapter-dot-label">{ch.label}</span>
              <span className="chapter-dot" />
            </button>
          ))}
        </div>
      </aside>

      {/* Bottom Real-Time Telemetry HUD */}
      <footer className="hero-hud" aria-label="Orbital Telemetry HUD">
        <div className="hud-metric">
          <span className="hud-kicker">ORBITAL ALTITUDE</span>
          <strong className="hud-value">{altitudeKm.toLocaleString()} km</strong>
          <span className="hud-sub">
            {sector
              ? `${sector.latitude.toFixed(2)}°N ${sector.longitude.toFixed(2)}°E · ${sector.label.toUpperCase()}`
              : "LOCATING LIVE SECTOR..."}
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

      {/* Scroll Story Chapters */}
      <main className="landing-story">
        {/* Chapter 1: Hero Orbit */}
        <section className="story-beat hero-beat">
          <div className="beat-card">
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
                <Mic size={17} /> Launch Hands-Free Voice Agent
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={() => (window.location.href = "/api/v1/agent/download")}
              >
                <Download size={16} /> Desktop Agent (.zip)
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
              <ArrowDown size={14} /> Scroll to fly from orbit into real-time sector telemetry
            </div>
          </div>
        </section>

        {/* Chapter 2: The Compound Threat */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 01 · THE COMPOUND THREAT</span>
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

        {/* Chapter 3: Cascading Impact Chain */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 02 · CASCADE TOPOLOGY</span>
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

        {/* Chapter 4: Hybrid Voice Swarm */}
        <section className="story-beat">
          <div className="beat-card hero-sheet">
            <span className="beat-eyebrow">CHAPTER 03 · HYBRID VOICE SWARM</span>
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

        {/* Chapter 5: Launch Portal & Desktop Installer */}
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
          </div>
        </section>
      </main>
    </div>
  );
}
