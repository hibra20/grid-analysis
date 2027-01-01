import { useEffect, useMemo, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  SkipForward,
} from "lucide-react";
import { LiquidGlassButton, LiquidGlassSurface } from "./liquid/LiquidGlass";
import { nextStudyTime } from "../util/scenarioIntelligence";
import { stageMarks } from "../util/map/mapVariations";

const date = new Intl.DateTimeFormat("de-DE", {
  timeZone: "UTC",
  dateStyle: "short",
  timeStyle: "short",
});

const NO_STAGES: readonly { t: number; label: string }[] = [];

export default function SimulationTimeDock({
  times,
  time,
  onPick,
  criticalTimes = [],
  busy = false,
  stages = NO_STAGES,
}: {
  times: readonly number[];
  time: number | null;
  onPick: (time: number) => void;
  criticalTimes?: readonly number[];
  busy?: boolean;
  /** Expansion stages of the network, marked where they take effect. */
  stages?: readonly { t: number; label: string }[];
}) {
  const [playing, setPlaying] = useState(false),
    [speed, setSpeed] = useState(1),
    [note, setNote] = useState("");
  const index = time === null ? -1 : times.indexOf(time);
  const critical = useMemo(() => new Set(criticalTimes), [criticalTimes]);
  // One mark per small screen bucket: all critical timestamps remain available to the jump operation.
  const marks = useMemo(() => {
    const groups = new Set<number>();
    times.forEach((t, i) => {
      if (critical.has(t))
        groups.add(Math.round((i / Math.max(1, times.length - 1)) * 500));
    });
    return [...groups];
  }, [times, critical]);
  const stageTicks = useMemo(() => stageMarks([...stages], times), [stages, times]);
  // Visual runs use screen buckets only; they do not imply a calculated violation duration.
  const bands = useMemo(() => {
    const runs: { start: number; end: number }[] = [];
    // Small gaps are bridged, so a dense series reads as one band instead of a comb of single lines.
    for (const mark of [...marks].sort((a, b) => a - b)) {
      const last = runs[runs.length - 1];
      if (last && mark <= last.end + 4) last.end = mark;
      else runs.push({ start: mark, end: mark });
    }
    return runs;
  }, [marks]);
  // Single ticks only help while they are few; above that the bands carry the information.
  const showTicks = marks.length <= 40;
  useEffect(() => {
    if (!playing || busy) return;
    const next = nextStudyTime(times, time, 1);
    if (next === null) {
      setPlaying(false);
      return;
    }
    const timer = window.setTimeout(() => onPick(next), 800 / speed);
    return () => clearTimeout(timer);
  }, [playing, busy, speed, times, time, onPick]);
  useEffect(() => {
    setPlaying(false);
  }, [times]);
  const pick = (direction: 1 | -1) => {
    setPlaying(false);
    const next = nextStudyTime(times, time, direction);
    if (next !== null) onPick(next);
  };
  const jump = () => {
    setPlaying(false);
    const next = times.find(
      (t) => (time === null || t > time) && critical.has(t),
    );
    if (next !== undefined) {
      onPick(next);
      setNote("Nächster gespeicherter Grenzverletzungszeitpunkt.");
    } else setNote("Kein weiterer belegter Grenzverletzungszeitpunkt.");
  };
  return (
    <LiquidGlassSurface
      className="lp-time-dock"
      role="region"
      aria-label="Zeitnavigation"
    >
      <div className="lp-time-dock__controls">
        <LiquidGlassButton
          aria-label="Vorheriger Simulationszeitpunkt"
          disabled={nextStudyTime(times, time, -1) === null}
          onClick={() => pick(-1)}
        >
          <ChevronLeft size={16} />
        </LiquidGlassButton>
        <LiquidGlassButton
          className="lp-time-dock__play"
          aria-label={
            playing ? "Wiedergabe pausieren" : "Simulation wiedergeben"
          }
          aria-pressed={playing}
          disabled={!times.length}
          onClick={() => setPlaying((old) => !old)}
        >
          {playing ? <Pause size={16} /> : <Play size={16} />}
        </LiquidGlassButton>
        <LiquidGlassButton
          aria-label="Nächster Simulationszeitpunkt"
          disabled={nextStudyTime(times, time, 1) === null}
          onClick={() => pick(1)}
        >
          <ChevronRight size={16} />
        </LiquidGlassButton>
      </div>
      <div className="lp-time-dock__stamp">
        <span>Simulation · UTC</span>
        <strong>
          {time === null ? "Keine Studienzeitpunkte" : date.format(time * 1000)}
        </strong>
      </div>
      <div className="lp-time-dock__track">
        <div className="lp-time-dock__events" aria-hidden>
          {bands.map((band) => (
            <span
              key={band.start}
              style={{
                left: `${band.start / 5}%`,
                width: `${Math.max(0.2, (band.end - band.start) / 5)}%`,
              }}
            />
          ))}
          {showTicks && marks.map((mark) => (
            <i key={mark} style={{ left: `${mark / 5}%` }} />
          ))}
          {stageTicks.map(({ at, label }) => (
            <b key={at} title={`Ausbaustufe: ${label}`} style={{ left: `${at * 100}%` }} />
          ))}
        </div>
        <input
          type="range"
          aria-label="Gespeicherter Simulationszeitpunkt"
          min={0}
          max={Math.max(0, times.length - 1)}
          value={Math.max(0, index)}
          disabled={!times.length}
          aria-valuetext={
            time === null ? "Kein Zeitpunkt" : date.format(time * 1000) + " UTC"
          }
          onChange={(e) => {
            setPlaying(false);
            onPick(times[e.currentTarget.valueAsNumber]);
          }}
        />
        <small>
          <span>{times.length ? date.format(times[0] * 1000) : "—"}</span>
          <span>{index >= 0 ? `${index + 1} / ${times.length}` : "—"}</span>
          <span>
            {times.length ? date.format(times[times.length - 1] * 1000) : "—"}
          </span>
        </small>
      </div>
      <select
        aria-label="Wiedergabegeschwindigkeit"
        value={speed}
        onChange={(e) => setSpeed(Number(e.target.value))}
      >
        {[0.5, 1, 2, 4].map((value) => (
          <option key={value} value={value}>
            {value}×
          </option>
        ))}
      </select>
      <LiquidGlassButton
        aria-label="Zur nächsten Grenzwertverletzung"
        title="Nächster belegter kritischer Studienzeitpunkt"
        disabled={!criticalTimes.length}
        onClick={jump}
      >
        <SkipForward size={16} />
      </LiquidGlassButton>
      <label className="lp-time-dock__date">
        Datum und Uhrzeit · UTC
        <input
          type="datetime-local"
          aria-label="Zu UTC-Zeitpunkt springen"
          value={
            time === null
              ? ""
              : new Date(time * 1000).toISOString().slice(0, 16)
          }
          onChange={(e) => {
            const requested = Date.parse(e.target.value + "Z") / 1000;
            if (!Number.isFinite(requested) || !times.length) return;
            let lo = 0,
              hi = times.length;
            while (lo < hi) {
              const m = (lo + hi) >>> 1;
              if (times[m] < requested) lo = m + 1;
              else hi = m;
            }
            const after = times[Math.min(lo, times.length - 1)],
              before = times[Math.max(0, lo - 1)];
            const picked =
              Math.abs(before - requested) < Math.abs(after - requested)
                ? before
                : after;
            setPlaying(false);
            onPick(picked);
            setNote(
              picked === requested
                ? "Gespeicherter Zeitpunkt gewählt."
                : `Kein Ergebnis für die Eingabe; nächster gespeicherter Zeitpunkt: ${date.format(picked * 1000)} UTC.`,
            );
          }}
        />
      </label>
      <span className="sr-only" role="status">
        {note}
      </span>
    </LiquidGlassSurface>
  );
}
