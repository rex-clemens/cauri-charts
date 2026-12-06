-- 06/12/2026 : l'« arbitre » (rex-core, /opt/arbitre sur Hetzner) dépose ici son Top 20 Afrique de l'Ouest de la semaine.
-- publish-chart (GitHub Actions) le lit dans compute_regional_week : publié seulement si publiable = true et si les
-- règles de Cauri sont tenues (5 titres par pays au plus, sauf vrai tube ; 20 titres ; titres connus). Sinon, rien n'est
-- publié et le fondateur est prévenu. Décision du fondateur du 06/12/2026 (« b », « on garde 5 »).
CREATE TABLE IF NOT EXISTS arbitre_classements (
    period_key  text PRIMARY KEY,            -- 2026-W50 (semaine du vendredi au jeudi, comme chart_runs)
    debut       date NOT NULL,
    fin         date NOT NULL,
    publiable   boolean NOT NULL DEFAULT false,
    mesure      jsonb NOT NULL DEFAULT '{}', -- {marche, tubes, tubes_dans, manquent, surete}
    top         jsonb NOT NULL DEFAULT '[]', -- [{position, track_id, titre, sources, vrai_tube}]
    reglages    jsonb NOT NULL DEFAULT '{}',
    calcule_le  timestamptz NOT NULL DEFAULT now()
);
-- Le rôle d'écriture de l'arbitre (seulement cette table) est créé à part par un administrateur de PostgreSQL :
--   CREATE ROLE arbitre_ecrit LOGIN PASSWORD '…';
--   GRANT CONNECT ON DATABASE cauri TO arbitre_ecrit; GRANT USAGE ON SCHEMA public TO arbitre_ecrit;
--   GRANT SELECT, INSERT, UPDATE ON arbitre_classements TO arbitre_ecrit;
