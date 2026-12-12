// « Rex Finance avec Ingride », montage v3 (12/12/2026) : l'écran filmé en PLEIN CADRE (pas de téléphone),
// zoom fluide sur chaque bouton touché (effet « popup » + cercle), Ingride entre, montre, et repart aussitôt,
// du côté opposé au bouton pour ne rien cacher. Titre de partie discret en haut, sous-titres dans la bande du bas.
// Mêmes données que RexGuide (props.json de rex-capital-intelligence/video/preparer.py).
import { AbsoluteFill, Audio, Freeze, Img, OffthreadVideo, Sequence, interpolate, spring, staticFile, useCurrentFrame,
  useVideoConfig, Easing } from "remotion";
import { loadFont as montFont } from "@remotion/google-fonts/Montserrat";
import type { RexProps, SceneRex } from "./RexGuide";

const { fontFamily: MONT } = montFont("normal", { weights: ["600", "700", "800"] });
const VERT = "#1F6F5C", ENCRE = "#1A1A1A";
const L = 1080;                       // largeur de l'image
const ROGNE = 26;                     // bas du tournage rogné (bord de fenêtre)
type Ecran = { w: number; h: number; src: string };

/** Zoom vers le bouton touché : monte 0,35 s avant, tient 0,9 s, redescend en 0,5 s. */
function zoomA(f: number, touches: { t: number; x: number; y: number }[], k: number) {
  let z = 1, ox = L / 2, oy = 700;
  for (const t of touches) {
    const ft = Math.round(t.t * 30);
    const e = interpolate(f, [ft - 11, ft, ft + 27, ft + 42], [0, 1, 1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp",
      easing: Easing.inOut(Easing.cubic) });
    const zz = 1 + 0 * e;   // pas de zoom (Clément) : le « pop » des boutons se voit dans le tournage
    if (zz > z) { z = zz; ox = t.x * k; oy = t.y * k; }
  }
  return { z, ox, oy };
}

const Cercle: React.FC<{ x: number; y: number }> = ({ x, y }) => {
  const f = useCurrentFrame();
  const r = interpolate(f, [0, 16], [20, 90], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
  const o = interpolate(f, [0, 4, 20], [0, 0.9, 0], { extrapolateRight: "clamp" });
  return <>
    <div style={{ position: "absolute", left: x - r, top: y - r, width: r * 2, height: r * 2, borderRadius: "50%", border: `7px solid ${VERT}`, opacity: o }} />
    <div style={{ position: "absolute", left: x - 26, top: y - 26, width: 52, height: 52, borderRadius: "50%", background: "rgba(31,111,92,0.35)",
      opacity: interpolate(f, [0, 3, 14], [0, 1, 0], { extrapolateRight: "clamp" }) }} />
  </>;
};

const Ecran: React.FC<{ s: SceneRex; ecran: Ecran }> = ({ s, ecran }) => {
  const f = useCurrentFrame();
  const k = L / ecran.w, H = Math.round(ecran.h * k);
  const v = s.film!;
  const fin = v.duree ? Math.round(v.duree * 30) - 2 : Infinity;
  const video = <OffthreadVideo src={staticFile(ecran.src)} startFrom={Math.round(v.de * 30)} playbackRate={v.vitesse} muted style={{ width: L, height: H }} />;
  const { z, ox, oy } = zoomA(f, s.touches, k);
  return (
    <div style={{ position: "absolute", left: 0, top: 0, width: L, height: H - ROGNE, overflow: "hidden", background: "#fff" }}>
      <div style={{ position: "absolute", inset: 0, transform: `scale(${z})`, transformOrigin: `${ox}px ${oy}px` }}>
        {f > fin ? <Freeze frame={fin}>{video}</Freeze> : video}
        {s.touches.map((t, i) => (
          <Sequence key={i} from={Math.round(t.t * 30)} durationInFrames={22} layout="none">
            <Cercle x={t.x * k} y={t.y * k} />
            <Audio src={staticFile("rex/clic.wav")} volume={0.4} />
          </Sequence>
        ))}
      </div>
    </div>
  );
};

/** Ingride passe : entre du côté opposé au bouton, montre, et repart (≈ 1,7 s).
 *  « buste » : elle monte du bas de l'écran, cadrée à la taille (plus proche) ; sinon en pied, sur le côté. */
const Passage: React.FC<{ x: number; y: number; k: number; hauteurEcran: number; pose: string; buste: boolean }> = ({ x, y, k, hauteurEcran, pose, buste }) => {
  const f = useCurrentFrame();
  const aDroite = x * k < L / 2;                  // bouton à gauche → Ingride à droite
  const sortie = interpolate(f, [0, 10, 40, 52], [1, 0, 0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic) });
  const miroir = `scaleX(${aDroite ? 1 : -1})`;
  if (buste) {
    const h = 420;
    return (
      <div style={{ position: "absolute", left: 0, top: 0, width: L, height: hauteurEcran, overflow: "hidden", pointerEvents: "none" }}>
        <Img src={staticFile(`rex/buste-${pose.replace(".webp", ".png")}`)} style={{ position: "absolute", height: h, top: hauteurEcran - h,
          [aDroite ? "right" : "left"]: 20, transform: `translateY(${sortie * (h + 20)}px) ${miroir}`,
          filter: "drop-shadow(0 10px 22px rgba(0,0,0,0.25))" }} />
      </div>
    );
  }
  const h = 440, haut = Math.min(Math.max(y * k - h * 0.35, 40), hauteurEcran - h);
  return (
    <Img src={staticFile(`rex/${pose}`)} style={{ position: "absolute", height: h, top: haut,
      [aDroite ? "right" : "left"]: -70, transform: `translateX(${(aDroite ? 1 : -1) * sortie * 380}px) ${miroir}`,
      filter: "drop-shadow(0 12px 24px rgba(0,0,0,0.25))" }} />
  );
};

const TitrePartie: React.FC<{ titre: string; legende: string; n: number }> = ({ titre, legende, n }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f, fps, config: { damping: 18 } });
  const sortie = interpolate(f, [70, 90], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const kl = spring({ frame: f - Math.round(n * 0.55), fps, config: { damping: 16 } });
  return <>
    {titre && <div style={{ position: "absolute", top: 36, left: 36, opacity: k * sortie, transform: `translateY(${(1 - k) * -20}px)`,
      fontFamily: MONT, fontWeight: 800, fontSize: 40, color: "#fff", background: "rgba(26,26,26,0.82)", borderRadius: 18, padding: "12px 22px" }}>{titre}</div>}
    {legende && <div style={{ position: "absolute", top: 36, right: 36, opacity: kl * interpolate(f, [n - 20, n - 5], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }),
      fontFamily: MONT, fontWeight: 700, fontSize: 32, color: "#fff", background: VERT, borderRadius: 40, padding: "10px 24px", maxWidth: 600, textAlign: "right" }}>{legende}</div>}
  </>;
};

const SousTitres: React.FC<{ morceaux: { t0: number; t1: number; texte: string }[]; haut: number }> = ({ morceaux, haut }) => {
  const t = useCurrentFrame() / 30;
  const m = morceaux.find((x, i) => t >= x.t0 - 0.1 && t < (morceaux[i + 1]?.t0 ?? x.t1 + 0.6) - 0.05);
  return (
    <div style={{ position: "absolute", left: 0, right: 0, top: haut, bottom: 0, background: "#F7F7F5", display: "flex", alignItems: "center", justifyContent: "center", padding: "0 60px" }}>
      {m && <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 44, lineHeight: 1.3, color: ENCRE, textAlign: "center" }}>{m.texte}</div>}
    </div>
  );
};

const Speciale: React.FC<{ s: SceneRex }> = ({ s }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const k = spring({ frame: f, fps, config: { damping: 18 } });
  return (
    <AbsoluteFill style={{ background: "linear-gradient(180deg, #F7F7F5 0%, #E2EFE9 100%)" }}>
      <div style={{ position: "absolute", top: 170, left: 0, right: 0, textAlign: "center", opacity: k }}>
        <Img src={staticFile("rex/logo.png")} style={{ width: 140, height: 140, borderRadius: 32 }} />
        <div style={{ fontFamily: MONT, fontWeight: 800, fontSize: 88, color: ENCRE, marginTop: 18 }}>Rex Finance</div>
        <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 40, color: VERT, marginTop: 8 }}>
          {s.speciale === "intro" ? "avec Ingride, ton assistante" : "Gratuit · sans publicité"}</div>
        {s.speciale === "fin" && <div style={{ fontFamily: MONT, fontWeight: 700, fontSize: 34, color: "#5E5E58", marginTop: 26 }}>capital.clementagbalenyokokou.fr</div>}
      </div>
      <Img src={staticFile(`rex/${s.pose}`)} style={{ position: "absolute", height: 1000, bottom: 150, left: 0, right: 0, margin: "0 auto",
        transform: `translateY(${(1 - spring({ frame: f - 6, fps, config: { damping: 14 } })) * 200}px)` }} />
    </AbsoluteFill>
  );
};

const volumeMusique = (scenes: SceneRex[]) => (f: number) => {
  const t = f / 30;
  return scenes.some((s) => s.voix && s.vd && t > s.d + 0.15 && t < s.d + 0.3 + s.vd + 0.2) ? 0.045 : 0.13;
};

export const RexGuide2: React.FC<RexProps> = ({ scenes, musique, ecran }) => {
  const e = ecran ?? { w: 390, h: 844, src: "rex/film.mp4" };
  const k = L / e.w, hauteurEcran = Math.round(e.h * k) - ROGNE;
  return (
    <AbsoluteFill style={{ background: "#F7F7F5" }}>
      <Audio src={staticFile(`rex/${musique || "lit-veille.mp3"}`)} loop volume={volumeMusique(scenes)} />
      {scenes.map((s, i) => {
        const de = Math.round(s.d * 30), n = Math.max(1, Math.round((s.f - s.d) * 30));
        // Ingride passe aux touches importantes seulement : la première de la partie, puis au plus une toutes les 4 s
        const passages: typeof s.touches = [];
        for (const t of s.touches) if (!passages.length || t.t - passages[passages.length - 1].t > 4) passages.push(t);
        return (
          <Sequence key={i} from={de} durationInFrames={n}>
            {s.speciale ? <Speciale s={s} /> : <>
              {s.film && <Ecran s={s} ecran={e} />}
              {passages.slice(0, 2).map((t, j) => (
                <Sequence key={j} from={Math.max(0, Math.round(t.t * 30) - 14)} durationInFrames={54} layout="none">
                  <Passage x={t.x} y={t.y} k={k} hauteurEcran={hauteurEcran} pose={s.pose}
                    buste={j === 0 && t.y * k < hauteurEcran - 480} />
                </Sequence>
              ))}
              <TitrePartie titre={s.titre} legende={s.legende} n={n} />
            </>}
            {!s.speciale && s.morceaux && <SousTitres morceaux={s.morceaux} haut={hauteurEcran} />}
            {s.speciale && s.morceaux && <SousTitres morceaux={s.morceaux} haut={1680} />}
            {s.voix && <Sequence from={9}><Audio src={staticFile(`rex/${s.voix}`)} volume={1} /></Sequence>}
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
