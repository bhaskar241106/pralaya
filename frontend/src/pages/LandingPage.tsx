import { useEffect, useState } from "react";
import { ArrowDown, ArrowRight, Cpu, Download, Globe2, Mic, ShieldCheck, Waves } from "lucide-react";
import { GlobeCanvas } from "../components/GlobeCanvas";

interface LandingPageProps {
  onOpenVoiceAgent: () => void;
  onOpenCommandConsole: () => void;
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
  onOpenVoiceAgent,
  onOpenCommandConsole,
}: LandingPageProps) {
  const [scrollProgress, setScrollProgress] = useState(0);

  useEffect(() => {
    const onScroll = () => {
      const docHeight =
        document.documentElement.scrollHeight - window.innerHeight;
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

  const downloadDesktopAgent = () => {
    window.location.href = "/api/v1/agent/download";
  };

  return (
    <div className="landing-root">
      {/* Sticky Full-Screen 3D WebGL Globe Stage */}
      <div className="globe-backdrop">
        <GlobeCanvas scrollProgress={scrollProgress} />
        <div className="globe-vignette" />
      </div>

      {/* Minimal Floating Top Navigation (Zero Backend/Login Clutter) */}
      <header className="landing-nav">
        <div className="landing-brand">
          <span className="brand-orb-mark">P</span>
          <div>
            <span className="landing-brand-name">PRALAYA-X</span>
            <span className="landing-brand-sub">ప్రళయ-X · VOICE SWARM</span>
          </div>
        </div>

        <nav className="landing-nav-actions">
          <button
            type="button"
            className="landing-link-btn"
            onClick={downloadDesktopAgent}
          >
            <Download size={14} /> Desktop Agent
          </button>
          <button
            type="button"
            className="landing-link-btn"
            onClick={onOpenCommandConsole}
          >
            <Globe2 size={14} /> Command Map
          </button>
          <button
            type="button"
            className="landing-primary-pill"
            onClick={onOpenVoiceAgent}
          >
            <Mic size={14} /> Launch Voice Agent
          </button>
        </nav>
      </header>

      {/* Scroll-Driven Telemetry Progress Rail */}
      <div className="scroll-hud-rail" aria-hidden="true">
        <div
          className="scroll-hud-fill"
          style={{ height: `${Math.round(scrollProgress * 100)}%` }}
        />
      </div>

      {/* Scroll Story Chapters */}
      <main className="landing-story">
        {/* Chapter 1: Hero Orbit */}
        <section className="story-beat hero-beat">
          <div className="beat-card">
            <span className="beat-eyebrow">
              VOICE-FIRST MULTI-HAZARD INTELLIGENCE · ANDHRA PRADESH
            </span>
            <h1 className="beat-h1">
              One spoken report.
              <br />
              Twelve specialist agents.
            </h1>
            <p className="beat-copy">
              Speak naturally in Telugu, English, or Tenglish — no keyboard required.
              PRALAYA-X connects live weather, OpenStreetMap infrastructure, and cascading
              dependency graphs into an officer-approved action plan in seconds.
            </p>
            <div className="beat-cta-row">
              <button
                type="button"
                className="cta-hero-primary"
                onClick={onOpenVoiceAgent}
              >
                <Mic size={18} /> Launch Hands-Free Voice Agent
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={downloadDesktopAgent}
              >
                <Download size={17} /> Download Desktop Agent (.zip)
              </button>
            </div>
            <div className="scroll-cue">
              <ArrowDown size={14} /> Scroll to fly from orbit into the cascade engine
            </div>
          </div>
        </section>

        {/* Chapter 2: The Problem (Coastal & Flood Reality) */}
        <section className="story-beat">
          <div className="beat-card glass-dark">
            <span className="beat-eyebrow">CHAPTER 01 · THE COMPOUND THREAT</span>
            <h2 className="beat-h2">
              Disasters fail through cascading links, never isolated alerts.
            </h2>
            <p className="beat-copy">
              Along Andhra Pradesh&apos;s coastline, a single storm triggers canal overflow,
              underpass inundation, ambulance isolation, and 132kV substation trips across
              separate government departments.
            </p>
            <div className="stat-trio">
              <div className="stat-box">
                <strong>1,053 km</strong>
                <span>Exposed AP Coastline</span>
              </div>
              <div className="stat-box">
                <strong>62+</strong>
                <span>Major Cyclones Tracked</span>
              </div>
              <div className="stat-box">
                <strong>₹87,741 cr</strong>
                <span>Historical Cyclone Losses</span>
              </div>
            </div>
          </div>
        </section>

        {/* Chapter 3: Cascading Impact Chain */}
        <section className="story-beat beat-right">
          <div className="beat-card glass-dark">
            <span className="beat-eyebrow">CHAPTER 02 · CASCADE TOPOLOGY</span>
            <h2 className="beat-h2">
              Real-time BFS + OSRM Dijkstra routing before roads go underwater.
            </h2>
            <p className="beat-copy">
              The swarm intersects live Open-Meteo rainfall and OpenStreetMap facilities,
              walks multi-hop dependency chains, and computes passable emergency bypasses
              automatically.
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

        {/* Chapter 4: 12-Agent Voice-Only Swarm */}
        <section className="story-beat">
          <div className="beat-card glass-dark">
            <span className="beat-eyebrow">CHAPTER 03 · HYBRID VOICE SWARM</span>
            <h2 className="beat-h2">
              Pure voice in. Online cloud speed, offline local resilience.
            </h2>
            <p className="beat-copy">
              Runs hands-free on any laptop or workstation: Sarvam Telugu STT/TTS + Groq
              cloud reasoning online, failing over automatically to local faster-whisper
              and Qwen3 8B on your GPU when connectivity drops.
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

        {/* Chapter 5: Download Desktop Agent + Launch */}
        <section className="story-beat hero-beat">
          <div className="beat-card glass-dark final-cta-card">
            <span className="beat-eyebrow">
              <ShieldCheck size={13} /> HUMAN-APPROVED · ZERO-KEYBOARD READY
            </span>
            <h2 className="beat-h2">
              Use the Voice Agent right here, or install it directly on your laptop.
            </h2>
            <p className="beat-copy">
              Download the standalone <strong>PRALAYA-X Desktop Voice Agent</strong> for
              continuous hands-free microphone listening, local Qwen3 8B offline fallback,
              and voice-command approvals — zero browser or keyboard required.
            </p>
            <div className="beat-cta-row">
              <button
                type="button"
                className="cta-hero-primary"
                onClick={onOpenVoiceAgent}
              >
                <Mic size={18} /> Open Hands-Free Voice Agent
              </button>
              <button
                type="button"
                className="cta-hero-secondary"
                onClick={downloadDesktopAgent}
              >
                <Download size={17} /> Download PRALAYA-X-Voice-Agent.zip
              </button>
              <button
                type="button"
                className="cta-hero-ghost"
                onClick={onOpenCommandConsole}
              >
                <Waves size={16} /> Open Operations Map Console
              </button>
            </div>
          </div>
        </section>
      </main>
    </div>
  );
}
