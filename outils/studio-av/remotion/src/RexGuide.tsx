// « Rex Finance avec Ingride » (12/12/2026) — vidéo guide verticale : le vrai écran de l'appli dans un téléphone,
// un titre par partie, un cercle à chaque toucher, une légende de ce qui se passe, Ingride et ses sous-titres.
// Les données (scènes, touchers, voix) sont préparées par rex-capital-intelligence/video/preparer.py.
import { AbsoluteFill, Audio, Freeze, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame,
  useVideoConfig, Easing } from "remotion";
import { loadFont as montFont } from "@remotion/google-fonts/Montserrat";

const { fontFamily: MONT } = montFont("normal", { weights: ["500", "700", "800"] });
const VERT = "#1F6F5C", ENCRE = "#1A1A1A", DOUX = "#5E5E58";

type Touche = { t: number; x: number; y: number };   // t en s dans la scène, x/y en px CSS (écran 390 × 844)
export type SceneRex = {
  d: number;            // début (s) dans la vidéo finale
  f: number;            // fin (s)
  titre: string;        // « 2 · Noter une dépense »
  legende: string;      // ce qui se passe, en court
  sous: string;         // sous-titre (ce que dit Ingride)
  pose: string;         // fichier webp d'Ingride
  voix: string | null;  // fichier audio de la voix
  vd?: number;          // durée de la voix (s)
  morceaux?: { t0: number; t1: number; texte: string }[] | null;  // sous-titres calés sur la voix (s, depuis le début de scène)
  cadenas?: boolean;    // partie « tes données » : cadenas animé sur l'écran
  film: { de: number; vitesse: number; duree?: number } | null;  // morceau du tournage montré (null : écran Ingride seule)
  touches: Touche[];
  speciale?: "intro" | "fin";
};
export type RexProps = { duree: number; scenes: SceneRex[]; musique?: string;
  ecran?: { w: number; h: number; src: string } };   // taille (points CSS) et fichier du tournage ; défaut : 390 × 844, film.mp4
export const dureeRex = (p: RexProps) => Math.max(30, Math.round(p.duree * 30));

// le téléphone : écran du tournage (390 × 844 ou 360 × 520 points CSS) affiché sur 600 px de large
const TY = 330;
type Ecran = { w: number; h: number; src: string };
const ECRAN_DEFAUT: Ecran = { w: 390, h: 844, src: "rex/film.mp4" };

const Fond: React.FC = () => (
  <AbsoluteFill style={{ background: "linear-gradient(180deg, #F7F7F5 0%, #EEF6F2 55%, #E2EFE9 100%)" }} />
);

const Titre: React.FC<{ s: SceneRex }> = ({ s }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f, fps, config: { damping: 18 } });
  return (
    <div style={{ position: "absolute", top: 70, left: 60, right: 60, display: "flex", alignItems: "center", gap: 22,
      opacity: k, transform: `translateY(${(1 - k) * -30}px)` }}>
      <Img src={staticFile("rex/logo.png")} style={{ width: 74, height: 74, borderRadius: 18 }} />
      <div>
        <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 30, color: VERT, letterSpacing: 1 }}>REX FINANCE</div>
        <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 52, color: ENCRE, lineHeight: 1.1 }}>{s.titre}</div>
      </div>
    </div>
  );
};

const Cercle: React.FC<{ x: number; y: number }> = ({ x, y }) => {
  const f = useCurrentFrame();
  const r = interpolate(f, [0, 14], [18, 70], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
  const o = interpolate(f, [0, 4, 18], [0, 0.95, 0], { extrapolateRight: "clamp" });
  return <>
    <div style={{ position: "absolute", left: x - r, top: y - r, width: r * 2, height: r * 2, borderRadius: "50%",
      border: `6px solid ${VERT}`, opacity: o }} />
    <div style={{ position: "absolute", left: x - 22, top: y - 22, width: 44, height: 44, borderRadius: "50%",
      background: "rgba(31,111,92,0.35)", opacity: interpolate(f, [0, 3, 12], [0, 1, 0], { extrapolateRight: "clamp" }) }} />
  </>;
};

const Telephone: React.FC<{ s: SceneRex; ecran: Ecran }> = ({ s, ecran }) => {
  // écran plus trapu (tournage 360 × 520) : téléphone plus large, pour rester lisible
  const EW = ecran.h / ecran.w < 1.8 ? 760 : 600, TX = (1080 - EW) / 2;
  const EH = Math.round(EW * ecran.h / ecran.w), K = EW / ecran.w;
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f, fps, config: { damping: 20 } });
  const v = s.film!;
  return (
    <div style={{ position: "absolute", left: TX - 18, top: TY - 18, width: EW + 36, height: EH + 36, borderRadius: 70,
      background: "#151515", boxShadow: "0 30px 80px rgba(0,0,0,0.25)", transform: `scale(${0.94 + 0.06 * k})`, opacity: k }}>
      <div style={{ position: "absolute", left: 18, top: 18, width: EW, height: EH, borderRadius: 54, overflow: "hidden", background: "#fff" }}>
        {(() => {
          // après la fin de son morceau de tournage, le dernier plan reste figé (jamais d'image de la partie suivante)
          const fin = v.duree ? Math.round(v.duree * 30) - 2 : Infinity;
          const video = <OffthreadVideo src={staticFile(ecran.src)} startFrom={Math.round(v.de * 30)} playbackRate={v.vitesse} muted
            style={{ width: EW, height: EH }} />;
          return f > fin ? <Freeze frame={fin}>{video}</Freeze> : video;
        })()}
        {s.touches.map((t, i) => (
          <Sequence key={i} from={Math.round(t.t * 30)} durationInFrames={20} layout="none">
            <Cercle x={t.x * K} y={t.y * K} />
            <Audio src={staticFile("rex/clic.wav")} volume={0.45} />
          </Sequence>
        ))}
      </div>
    </div>
  );
};

// la légende dit le résultat : elle arrive quand l'action est faite (vers 55 % de la partie)
const Legende: React.FC<{ texte: string; debut: number }> = ({ texte, debut }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f - debut, fps, config: { damping: 16 } });
  if (!texte) return null;
  return (
    <div style={{ position: "absolute", top: 205, left: 0, right: 0, display: "flex", justifyContent: "center", opacity: k,
      transform: `translateY(${(1 - k) * 20}px)` }}>
      <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 34, color: "#fff", background: VERT, borderRadius: 40,
        padding: "12px 30px", display: "flex", alignItems: "center", gap: 14 }}>
        <span style={{ width: 16, height: 16, borderRadius: 8, background: "#9FD0C0", display: "inline-block" }} />{texte}
      </div>
    </div>
  );
};

const SousTitre: React.FC<{ texte: string; duree: number }> = ({ texte, duree }) => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 8, duree * 30 - 8, duree * 30], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <div style={{ position: "absolute", bottom: 70, left: 60, right: 260, opacity: o }}>
      <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 36, lineHeight: 1.35, color: ENCRE, background: "rgba(255,255,255,0.94)",
        borderRadius: 26, padding: "20px 26px", boxShadow: "0 10px 30px rgba(0,0,0,0.12)" }}>{texte}</div>
    </div>
  );
};

const SousTitresCales: React.FC<{ morceaux: { t0: number; t1: number; texte: string }[] }> = ({ morceaux }) => {
  const t = useCurrentFrame() / 30;
  const m = morceaux.find((x, i) => t >= x.t0 - 0.1 && t < (morceaux[i + 1]?.t0 ?? x.t1 + 0.6) - 0.05);
  if (!m) return null;
  return (
    <div style={{ position: "absolute", bottom: 70, left: 60, right: 260 }}>
      <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 38, lineHeight: 1.35, color: ENCRE, background: "rgba(255,255,255,0.95)",
        borderRadius: 26, padding: "20px 26px", boxShadow: "0 10px 30px rgba(0,0,0,0.12)" }}>{m.texte}</div>
    </div>
  );
};

// cadenas qui se ferme, posé sur l'écran du téléphone
const Cadenas: React.FC = () => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f - 20, fps, config: { damping: 12 } });
  const ferme = spring({ frame: f - 45, fps, config: { damping: 9 } });
  const anse = interpolate(ferme, [0, 1], [-38, 0]);
  return (
    <div style={{ position: "absolute", left: 540 - 150, top: 760, width: 300, height: 340, opacity: k, transform: `scale(${0.6 + 0.4 * k})` }}>
      <div style={{ position: "absolute", inset: -40, borderRadius: "50%", background: "radial-gradient(circle, rgba(31,111,92,0.28) 0%, rgba(31,111,92,0) 70%)" }} />
      <svg viewBox="0 0 300 340" width={300} height={340} style={{ position: "absolute" }}>
        <path d={`M85 ${150 + anse} V100 a65 65 0 0 1 130 0 V150`} fill="none" stroke={VERT} strokeWidth={30} strokeLinecap="round"
          transform={`translate(0 ${anse})`} />
        <rect x={40} y={150} width={220} height={170} rx={34} fill={VERT} />
        <circle cx={150} cy={222} r={22} fill="#fff" />
        <rect x={141} y={230} width={18} height={50} rx={9} fill="#fff" />
      </svg>
    </div>
  );
};

const Ingride: React.FC<{ pose: string; grande?: boolean }> = ({ pose, grande }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f - 6, fps, config: { damping: 14 } });
  const respire = Math.sin(f / 18) * 4;
  const h = grande ? 1100 : 560;
  return (
    <Img src={staticFile(`rex/${pose}`)} style={{ position: "absolute", height: h, bottom: grande ? 120 : -10,
      right: grande ? 0 : -10, left: grande ? 0 : undefined, margin: grande ? "0 auto" : undefined,
      transform: `translateY(${(1 - k) * 200 + respire}px)`, opacity: k }} />
  );
};

const Speciale: React.FC<{ s: SceneRex }> = ({ s }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f, fps, config: { damping: 18 } });
  return (
    <AbsoluteFill>
      <div style={{ position: "absolute", top: 150, left: 0, right: 0, textAlign: "center", opacity: k }}>
        <Img src={staticFile("rex/logo.png")} style={{ width: 130, height: 130, borderRadius: 30 }} />
        <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 84, color: ENCRE, marginTop: 18 }}>Rex Finance</div>
        <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 38, color: VERT, marginTop: 8 }}>
          {s.speciale === "intro" ? "avec Ingride, ton assistante" : "Gratuit · sans publicité"}
        </div>
        {s.speciale === "fin" && <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 34, color: DOUX, marginTop: 26 }}>
          capital.clementagbalenyokokou.fr</div>}
      </div>
      <Ingride pose={s.pose} grande />
    </AbsoluteFill>
  );
};

// la musique baisse quand Ingride parle (début de voix 0,3 s après le début de scène)
const volumeMusique = (scenes: SceneRex[]) => (f: number) => {
  const t = f / 30;
  const parle = scenes.some((s) => s.voix && s.vd && t > s.d + 0.15 && t < s.d + 0.3 + s.vd + 0.2);
  return parle ? 0.045 : 0.13;
};

export const RexGuide: React.FC<RexProps> = ({ scenes, musique, ecran = ECRAN_DEFAUT }) => (
  <AbsoluteFill style={{ background: "#F7F7F5" }}>
    <Fond />
    <Audio src={staticFile(`rex/${musique || "lit-veille.mp3"}`)} loop volume={volumeMusique(scenes)} />
    {scenes.map((s, i) => {
      const de = Math.round(s.d * 30), n = Math.max(1, Math.round((s.f - s.d) * 30));
      return (
        <Sequence key={i} from={de} durationInFrames={n}>
          {s.speciale ? <Speciale s={s} /> : <>
            <Titre s={s} />
            <Legende texte={s.legende} debut={Math.round(n * 0.55)} />
            {s.film && <Telephone s={s} ecran={ecran} />}
            <Ingride pose={s.pose} />
          </>}
          {s.cadenas && <Cadenas />}
          {s.morceaux && s.morceaux.length ? <SousTitresCales morceaux={s.morceaux} />
            : s.sous && <Sequence from={6}><SousTitre texte={s.sous} duree={(s.f - s.d) - 0.2} /></Sequence>}
          {s.voix && <Sequence from={9}><Audio src={staticFile(`rex/${s.voix}`)} volume={1} /></Sequence>}
        </Sequence>
      );
    })}
  </AbsoluteFill>
);
