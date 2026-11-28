// La mascotte danse en style anime 2D (28/11/2026) : une pose par temps de la musique, rebond « squash & stretch »,
// traits de vitesse et zoom sur les temps forts. Poses et décor dessinés par Gemini, détourés (rembg isnet-anime).
import React from "react";
import { AbsoluteFill, Audio, Img, interpolate, random, staticFile, useCurrentFrame, Easing } from "remotion";
import { loadFont as antonFont } from "@remotion/google-fonts/Anton";
import { loadFont as montFont } from "@remotion/google-fonts/Montserrat";

const { fontFamily: ANTON } = antonFont();
const { fontFamily: MONT } = montFont("normal", { weights: ["800", "900"] });
const FPS = 30;

export type DanseProps = { duree: number; periode: number; premier: number; son: string | null; decor: string; poses: string[];
  ordre: number[]; haut: string; bas: string; logo: string;
  // 29/11/2026 : marche égyptienne à l'entrée (de la droite) et à la sortie (vers la gauche), tête qui glisse sur chaque temps
  // 29/11/2026 (bis) : trois dessins Gemini du même corps, seule la tête change (« un découpage n'est pas réaliste »)
  egypte?: { avant: string; milieu: string; arriere: string; temps_entree: number; temps_danse: number } };

// marche égyptienne : sur chaque temps, la tête part en avant, revient, part en arrière, revient (glissé du pigeon) ;
// le corps avance par petits pas secs. Les trois images sont toutes chargées, une seule est visible (pas de clignotement).
const Egypte: React.FC<{ e: NonNullable<DanseProps["egypte"]>; k: number; dans: number; de: number; a: number; n: number }> = ({ e, k, dans, de, a, n }) => {
  const pas = Math.min(n, k + interpolate(dans, [0, 0.3], [0, 1], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) }));
  const x = de + ((a - de) * pas) / n;
  const vue = dans < 0.25 ? "avant" : dans < 0.5 ? "milieu" : dans < 0.75 ? "arriere" : "milieu";
  const bob = -Math.abs(Math.sin(Math.PI * dans)) * 14;
  return (
    <div style={{ position: "absolute", left: 0, right: 0, bottom: 200, display: "flex", justifyContent: "center",
      transform: `translateX(${x}px) translateY(${bob}px)` }}>
      <div style={{ position: "relative", height: 1120 }}>
        {(["milieu", "avant", "arriere"] as const).map((c, i) => (
          <Img key={c} src={staticFile(e[c])} style={{ height: 1120, position: i ? "absolute" : "relative", left: 0, top: 0, opacity: vue === c ? 1 : 0 }} />
        ))}
      </div>
    </div>
  );
};

export const dureeDanse = (p: DanseProps) => Math.round(p.duree * FPS);

export const MascotteDanse: React.FC<DanseProps> = (p) => {
  const f = useCurrentFrame();
  const t = f / FPS;
  const k = Math.max(0, Math.floor((t - p.premier) / p.periode));          // numéro du temps en cours
  const dans = t < p.premier ? 1 : ((t - p.premier) % p.periode) / p.periode;   // 0 au temps, 1 juste avant le suivant
  const eg = p.egypte;
  const phase = !eg ? "danse" : k < eg.temps_entree ? "entree" : k < eg.temps_entree + eg.temps_danse ? "danse" : "sortie";
  const kd = eg ? Math.max(0, k - eg.temps_entree) : k;                      // temps depuis le début de la danse
  const pose = p.ordre[kd % p.ordre.length];
  const saut = pose === 5;
  // rebond : écrasé sur le temps, puis étiré et retour
  const sy = interpolate(dans, [0, 0.12, 0.35, 1], [0.9, 1.06, 1, 1], { extrapolateRight: "clamp" });
  const sx = interpolate(dans, [0, 0.12, 0.35, 1], [1.08, 0.96, 1, 1], { extrapolateRight: "clamp" });
  const dy = saut ? -Math.sin(Math.PI * Math.min(1, dans * 1.25)) * 140 : -Math.sin(Math.PI * dans) * 22;
  const fort = k % 4 === 0;                                                // temps fort : zoom et traits de vitesse
  const zoom = 1 + (fort ? interpolate(dans, [0, 0.4], [0.06, 0], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) }) : 0);
  const secousse = fort && dans < 0.15 ? (random("s" + k) - 0.5) * 14 : 0;
  const entree = eg ? 1 : interpolate(f, [0, 12], [0, 1], { extrapolateRight: "clamp", easing: Easing.out(Easing.back(1.6)) });
  const fin = interpolate(t, [p.duree - 0.8, p.duree], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ background: "#000", opacity: fin }}>
      <AbsoluteFill style={{ transform: `scale(${zoom * 1.04}) translateX(${secousse}px)` }}>
        <Img src={staticFile(p.decor)} style={{ width: "100%", height: "100%", objectFit: "cover" }} />
      </AbsoluteFill>
      {/* traits de vitesse façon anime sur les temps forts */}
      {fort && dans < 0.45 ? (
        <AbsoluteFill style={{ opacity: interpolate(dans, [0, 0.45], [0.85, 0]) }}>
          {Array.from({ length: 26 }).map((_, i) => {
            const a = (i / 26) * Math.PI * 2 + random("a" + k + i) * 0.2;
            return <div key={i} style={{ position: "absolute", left: 540, top: 1150, width: 900, height: 6 + random("w" + i) * 8,
              background: "linear-gradient(90deg, rgba(255,255,255,0), rgba(255,255,255,.9))", transformOrigin: "0 50%",
              transform: `rotate(${a}rad) translateX(${380 + random("d" + k + i) * 160}px)` }} />;
          })}
        </AbsoluteFill>
      ) : null}
      {/* ombre au sol (pendant la danse seulement : pendant la marche, elle resterait au milieu) */}
      {phase === "danse" ? <div style={{ position: "absolute", left: 540 - 230, top: 1690, width: 460, height: 70, borderRadius: "50%",
        background: "radial-gradient(ellipse, rgba(0,0,0,.45), rgba(0,0,0,0) 70%)", transform: `scale(${saut ? 1 + dy / 400 : sx})` }} /> : null}
      {phase === "danse" ? (
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 200, display: "flex", justifyContent: "center",
        transform: `translateY(${dy + (1 - entree) * 900}px) scale(${sx}, ${sy})`, transformOrigin: "50% 100%" }}>
        <Img src={staticFile(p.poses[pose - 1])} style={{ height: pose === 3 ? 980 : 1180, filter: "drop-shadow(0 0 0 #000) drop-shadow(6px 8px 0 rgba(0,0,0,.25))" }} />
      </div>
      ) : phase === "entree" ? <Egypte e={eg!} k={k} dans={dans} de={960} a={0} n={eg!.temps_entree} />
        : <Egypte e={eg!} k={k - eg!.temps_entree - eg!.temps_danse} dans={dans} de={0} a={-960} n={eg!.temps_entree} />}
      {/* textes */}
      <div style={{ position: "absolute", top: 150, left: 50, right: 50, textAlign: "center", fontFamily: ANTON, fontSize: 92, lineHeight: 1.02,
        color: "#fff", textTransform: "uppercase", WebkitTextStroke: "4px #16132b", paintOrder: "stroke",
        textShadow: "0 8px 0 #7B5CFF", transform: `rotate(-2deg) scale(${1 + (fort && dans < 0.2 ? 0.04 : 0)})` }}>{p.haut}</div>
      <div style={{ position: "absolute", bottom: 90, left: 0, right: 0, display: "flex", justifyContent: "center", alignItems: "center", gap: 20 }}>
        <Img src={staticFile(p.logo)} style={{ height: 70, filter: "drop-shadow(0 3px 8px rgba(0,0,0,.6))" }} />
        <div style={{ fontFamily: MONT, fontWeight: 900, fontSize: 38, color: "#fff", textShadow: "0 3px 10px rgba(0,0,0,.7)" }}>{p.bas}</div>
      </div>
      {p.son ? <Audio src={staticFile(p.son)} /> : null}
    </AbsoluteFill>
  );
};
