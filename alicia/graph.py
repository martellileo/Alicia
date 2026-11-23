"""
Grafo de Conhecimento Pessoal da Alicia (Personal Knowledge Graph).

Armazena fatos, conceitos, preferências, pessoas, lugares e projetos do usuário
em formato de grafo: (Entidade de Origem) --[relação]--> (Entidade de Destino).

Características:
1. Persistência em JSON (`data/knowledge_graph.json`).
2. Peso de confiança e relevância por aresta (reforçado ou enfraquecido por interações).
3. Busca semântica e busca por vizinhança de entidades (1-hop / 2-hop neighborhood).
4. Auto-extração assíncrona ou inline a partir de conversas.
5. Exportação de nós e arestas com coordenadas 2D simuladas (layout de forças)
   para renderização na interface gráfica (Cairo DrawingArea).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
import json
import math
from pathlib import Path
import random
import re
from typing import Any


@dataclass
class GraphNode:
    id: str  # identificador em minúsculas (ex: "léo", "presidente epitácio")
    label: str  # nome exibido (ex: "Léo", "Presidente Epitácio")
    category: str  # "person", "place", "tech", "preference", "activity", "project", "concept"
    weight: float = 1.0  # frequência de menção / importância
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())
    # Coordenadas físicas simuladas (para a tela de visualização)
    x: float = 0.0
    y: float = 0.0
    vx: float = 0.0
    vy: float = 0.0


@dataclass
class GraphEdge:
    source: str
    target: str
    relation: str  # ex: "mora_em", "estuda", "gosta_de", "usa", "trabalha_em"
    weight: float = 1.0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat())


class KnowledgeGraph:
    """Motor de Grafo de Conhecimento pessoal."""

    def __init__(self, data_path: Path | None = None) -> None:
        if data_path is None:
            data_path = Path(__file__).resolve().parent.parent / "data" / "knowledge_graph.json"
        self.data_path = data_path
        self.nodes: dict[str, GraphNode] = {}
        self.edges: list[GraphEdge] = []
        self._load()

    def _clean_label(self, name: str) -> str:
        s = name.strip()
        # Remove artigos iniciais, conectivos e verbos espúrios (ex: "a Nat" -> "Nat", "é Nat" -> "Nat", "o Léo" -> "Léo")
        s = re.sub(r"^(?:[aAoO]|[aA]s|[oO]s|[uU]m|[uU]ma|[éeÉe])\s+", "", s)
        return s.strip()

    def _normalize_id(self, name: str) -> str:
        clean = self._clean_label(name)
        s = clean.lower()
        s = re.sub(r"\s+", " ", s)
        return s.strip()

    def add_node(self, label: str, category: str = "concept", weight_delta: float = 0.2) -> GraphNode:
        clean_lbl = self._clean_label(label)
        nid = self._normalize_id(clean_lbl)
        if not nid:
            nid = "desconhecido"
            clean_lbl = "Desconhecido"
        now = datetime.now().isoformat()
        if nid in self.nodes:
            node = self.nodes[nid]
            node.weight += weight_delta
            node.updated_at = now
            if category != "concept":
                node.category = category
            return node
        
        # Posição inicial próxima ao centro com pequeno jitter
        node = GraphNode(
            id=nid,
            label=clean_lbl,
            category=category,
            weight=1.0,
            x=random.uniform(-40.0, 40.0),
            y=random.uniform(-40.0, 40.0),
        )
        self.nodes[nid] = node
        return node

    def add_relation(
        self,
        source_label: str,
        relation: str,
        target_label: str,
        source_category: str = "concept",
        target_category: str = "concept",
        weight_delta: float = 0.5,
    ) -> GraphEdge:
        src = self.add_node(source_label, source_category)
        tgt = self.add_node(target_label, target_category)
        rel_norm = relation.strip().lower().replace(" ", "_")

        now = datetime.now().isoformat()
        for edge in self.edges:
            if edge.source == src.id and edge.target == tgt.id and edge.relation == rel_norm:
                edge.weight += weight_delta
                edge.updated_at = now
                return edge

        new_edge = GraphEdge(
            source=src.id,
            target=tgt.id,
            relation=rel_norm,
            weight=1.0,
        )
        self.edges.append(new_edge)
        return new_edge

    def get_related(self, entity_label: str, depth: int = 1) -> list[str]:
        """Retorna frases legíveis das relações conectadas a uma entidade."""
        target_id = self._normalize_id(entity_label)
        if target_id not in self.nodes:
            # Tenta busca parcial
            candidates = [nid for nid in self.nodes if target_id in nid or nid in target_id]
            if candidates:
                target_id = candidates[0]
            else:
                return []

        results: list[str] = []
        visited_nodes = {target_id}
        current_layer = {target_id}
        seen_edges = set()

        for _ in range(depth):
            next_layer = set()
            for edge in self.edges:
                edge_key = (edge.source, edge.relation, edge.target)
                if edge.source in current_layer:
                    tgt_node = self.nodes.get(edge.target)
                    src_node = self.nodes.get(edge.source)
                    if tgt_node and src_node and edge_key not in seen_edges:
                        results.append(f"{src_node.label} --[{edge.relation}]--> {tgt_node.label}")
                        seen_edges.add(edge_key)
                    if edge.target not in visited_nodes:
                        visited_nodes.add(edge.target)
                        next_layer.add(edge.target)
                elif edge.target in current_layer:
                    tgt_node = self.nodes.get(edge.target)
                    src_node = self.nodes.get(edge.source)
                    if tgt_node and src_node and edge_key not in seen_edges:
                        results.append(f"{src_node.label} --[{edge.relation}]--> {tgt_node.label}")
                        seen_edges.add(edge_key)
                    if edge.source not in visited_nodes:
                        visited_nodes.add(edge.source)
                        next_layer.add(edge.source)
            current_layer = next_layer

        return results

    def remove_node(self, node_id_or_label: str) -> bool:
        """Remove um nó e todas as suas arestas conectadas."""
        nid = self._normalize_id(node_id_or_label)
        if nid not in self.nodes:
            return False
        del self.nodes[nid]
        self.edges = [e for e in self.edges if e.source != nid and e.target != nid]
        self.save()
        return True

    def remove_relation(self, source_label: str, relation: str, target_label: str) -> bool:
        """Remove uma aresta específica."""
        src_id = self._normalize_id(source_label)
        tgt_id = self._normalize_id(target_label)
        rel_norm = relation.strip().lower().replace(" ", "_")
        before_count = len(self.edges)
        self.edges = [
            e for e in self.edges
            if not (e.source == src_id and e.target == tgt_id and e.relation == rel_norm)
        ]
        if len(self.edges) < before_count:
            self._cleanup_ontology()
            self.save()
            return True
        return False

    def query_context_for_prompt(self, user_text: str) -> str:
        """
        Inspeciona o texto do usuário e retorna as conexões mais relevantes
        do Grafo de Conhecimento para alimentar a resposta da IA.
        """
        text_lower = user_text.lower()
        matched_facts: list[str] = []
        seen = set()

        # Fatos centrais sobre o Léo com profundidade 2 (captura Natalia e apelido Nat!)
        central_facts = self.get_related("léo", depth=2)
        for f in central_facts[:7]:
            if f not in seen:
                seen.add(f)
                matched_facts.append(f)

        # Checa entidades mencionadas no texto
        for nid, node in self.nodes.items():
            if len(nid) >= 3 and nid in text_lower:
                for f in self.get_related(nid, depth=2):
                    if f not in seen:
                        seen.add(f)
                        matched_facts.append(f)

        # Checa termos semânticos no texto (ex: namorada, apelido, faculdade, arch)
        semantic_map = {
            "namorada": ["namorada", "natalia", "nat"],
            "apelido": ["apelido", "natalia", "nat"],
            "onde moro": ["mora_em", "presidente epitácio"],
            "cidade": ["mora_em", "presidente epitácio"],
            "sistema": ["arch linux", "hyprland"],
        }
        for term, keys in semantic_map.items():
            if term in text_lower:
                for k in keys:
                    for f in self.get_related(k, depth=1):
                        if f not in seen:
                            seen.add(f)
                            matched_facts.append(f)

        if not matched_facts:
            return ""

        compact = [f.replace(" --[", ".").replace("]--> ", "=") for f in matched_facts[:8]]
        return "Grafo: " + "; ".join(compact)

    def step_simulation(self, dt: float = 0.05, center_x: float = 0.0, center_y: float = 0.0) -> None:
        """
        Simula forças físicas (molas e repulsão) para layout orgânico dos nós na UI.
        """
        node_list = list(self.nodes.values())
        if not node_list:
            return

        # 1. Repulsão entre nós (Coulomb + afastamento mínimo para evitar sobreposição)
        for i, n1 in enumerate(node_list):
            for n2 in node_list[i + 1:]:
                dx = n1.x - n2.x
                dy = n1.y - n2.y
                dist_sq = dx * dx + dy * dy + 25.0
                dist = math.sqrt(dist_sq)
                force = 1800.0 / dist_sq
                if dist < 42.0:
                    force += (42.0 - dist) * 0.25
                fx = (dx / dist) * force
                fy = (dy / dist) * force
                n1.vx += fx
                n1.vy += fy
                n2.vx -= fx
                n2.vy -= fy

        # 2. Atração pelas arestas (Hooke simples)
        for edge in self.edges:
            n1 = self.nodes.get(edge.source)
            n2 = self.nodes.get(edge.target)
            if not n1 or not n2:
                continue
            dx = n2.x - n1.x
            dy = n2.y - n1.y
            dist = math.hypot(dx, dy)
            target_dist = 95.0
            force = (dist - target_dist) * 0.045
            fx = (dx / (dist + 1e-4)) * force
            fy = (dy / (dist + 1e-4)) * force
            n1.vx += fx
            n1.vy += fy
            n2.vx -= fx
            n2.vy -= fy

        # 3. Gravidade suave em direção ao centro e amortecimento
        for n in node_list:
            # Gravidade central
            n.vx += (center_x - n.x) * 0.014
            n.vy += (center_y - n.y) * 0.014
            # Fricção
            n.vx *= 0.80
            n.vy *= 0.80
            n.x += n.vx * dt * 10.0
            n.y += n.vy * dt * 10.0

    def ingest_facts_from_text(self, text: str) -> int:
        """
        Heurística rápida para extrair fatos óbvios sem depender de chamadas externas de LLM.
        Garante ontologia encadeada correta:
        (Léo) --[namorada]--> (Natalia) e (Natalia) --[apelido]--> (Nat).
        Retorna quantas novas arestas foram criadas.
        """
        before_edges = {(e.source, e.relation, e.target) for e in self.edges}
        t = text.strip()
        lower = t.lower()

        # 1. Namorada e apelido encadeados
        # "minha namorada se chama X", "minha namorada é a X", "namorada: X"
        m_namorada = re.search(
            r"namorada\s+(?:se\s+chama|e|é)\s+(?:a\s+)?([a-zA-ZÀ-ÿ]+(?:\s+[a-zA-ZÀ-ÿ]+)?)",
            lower,
        )
        nome_namorada = None
        if m_namorada:
            raw_words = m_namorada.group(1).split()
            filtered_words = [
                w for w in raw_words
                if w not in ("e", "o", "a", "cujo", "cuja", "mas", "apelido", "que", "dela")
            ]
            if filtered_words:
                nome_namorada = self._clean_label(" ".join(filtered_words)).title()
                self.add_relation("Léo", "namorada", nome_namorada, "person", "person")

        # "apelido dela é X", "pode chamar ela de X", "chame ela de X"
        m_apelido = re.search(
            r"(?:apelido\s+(?:dela\s+é|dele\s+é|dela|dele|é)|(?:pode\s+)?chamar?\s+(?:ela|ele)\s+de)\s+(?:a\s+|o\s+)?([a-zA-ZÀ-ÿ0-9]+)",
            lower,
        )
        if m_apelido:
            raw_apelido = m_apelido.group(1).strip()
            apelido = self._clean_label(raw_apelido).title()
            target_entity = nome_namorada
            if not target_entity:
                # Procura no grafo se já existe namorada cadastrada
                for edge in self.edges:
                    if edge.source == "léo" and edge.relation in ("namorada", "tem_namorada"):
                        node = self.nodes.get(edge.target)
                        if node:
                            target_entity = node.label
                            break
            if target_entity:
                self.add_relation(target_entity, "apelido", apelido, "person", "person")
            else:
                self.add_relation("Léo", "apelido", apelido, "person", "person")

        # "meu apelido é X", "pode me chamar de X"
        m_meu_apelido = re.search(
            r"(?:meu\s+apelido\s+é|(?:pode\s+)?me\s+chamar\s+de)\s+(?:o\s+)?([a-zA-ZÀ-ÿ0-9]+)",
            lower,
        )
        if m_meu_apelido:
            meu_apelido = self._clean_label(m_meu_apelido.group(1).strip()).title()
            self.add_relation("Léo", "apelido", meu_apelido, "person", "person")

        # "meu navegador principal é o X", "meu navegador é X"
        m = re.search(r"navegador\s+(?:principal\s+)?(?:e|é)\s+(?:o\s+)?([a-zA-Z0-9\-_]{2,20})", lower)
        if m:
            nav = m.group(1).strip()
            self.add_relation("Léo", "navegador_padrao", nav, "person", "tech")

        # "eu moro em X", "moro em X"
        m = re.search(r"(?:^|[.!?]\s+|\beu\s+)moro\s+em\s+([a-zA-ZÀ-ÿ\s]{3,28})", lower)
        if m:
            cidade = m.group(1).split(",")[0].split(".")[0].strip().title()
            if len(cidade.split()) <= 3 and cidade.lower() not in {"casa", "um", "uma", "cima", "baixo"}:
                self.add_relation("Léo", "mora_em", cidade, "person", "place")

        # "eu estudo X" / "faço faculdade de X" (ignora substantivo "estudo de caso", "estudo sobre", etc.)
        m = re.search(r"(?:^|[.!?]\s+|\beu\s+)(?:estudo|faço\s+faculdade\s+de)\s+(?!de\s+caso\b|sobre\b|para\b)([a-zA-ZÀ-ÿ0-9\s]{3,30})", lower)
        if m:
            curso = re.split(r"[,.;!?]|\b(?:e|mas|que|porque|pois|na|no|em)\b", m.group(1))[0].strip().title()
            if curso and 1 <= len(curso.split()) <= 4:
                self.add_relation("Léo", "estuda", curso, "person", "activity")

        # Família / pessoas próximas: "minha mãe/meu pai/meu irmão/minha irmã se chama X"
        m_fam = re.search(
            r"(?:meu|minha)\s+(m[aã]e|pai|irm[aã]o|irm[aã]|av[oó]|av[oô]|tio|tia|cachorro|gato|pet)\s+(?:se\s+chama|é|e)\s+([a-zA-ZÀ-ÿ]{2,22})",
            lower,
        )
        if m_fam:
            rel_fam = m_fam.group(1).replace("ã", "a").replace("á", "a").replace("ó", "o").replace("ô", "o")
            nome_fam = self._clean_label(m_fam.group(2).strip()).title()
            self.add_relation("Léo", rel_fam, nome_fam, "person", "person")

        # TCC / Projeto: "meu tcc é sobre X", "estou trabalhando no projeto X"
        m_tcc = re.search(r"meu\s+tcc\s+(?:é|e)\s+(?:sobre\s+)?([a-zA-ZÀ-ÿ0-9\s\-]{3,35})", lower)
        if m_tcc:
            tema = m_tcc.group(1).split(",")[0].split(".")[0].strip()
            self.add_relation("Léo", "tcc_sobre", tema, "person", "project")

        # "meu amigo X", "meu colega X"
        m = re.search(r"meu\s+(?:amigo|colega|irmão|primo)\s+([a-zA-ZÀ-ÿ]{3,20})", lower)
        if m:
            amigo = m.group(1).strip().title()
            self.add_relation("Léo", "tem_amigo", amigo, "person", "person")

        # Contas / usuários em plataformas ("meu usuário do github é X", "meu github: X")
        m_acc = re.search(
            r"(?:usu[aá]rio|conta|nick|perfil|handle)?\s*(?:do|da|no|na|de)?\s*"
            r"(github|gitlab|discord|instagram|twitter|x|steam|email|e-mail|spotify|linkedin)"
            r"\s*(?:é|:)\s*([a-zA-Z0-9_.\-@]{2,40})",
            lower,
        )
        if m_acc:
            plat = m_acc.group(1).replace("e-mail", "email").strip()
            val = t[m_acc.start(2) : m_acc.end(2)].strip(" .,!?\"'`")
            bad_verbs = {"ver", "abrir", "usar", "fazer", "ter", "ser", "estar", "ir", "saber", "meu", "minha"}
            if val and val.lower() not in bad_verbs:
                self.add_relation("Léo", plat, val, "person", "tech")

        # Pedido explícito de memória: "guarde/salve/lembre ... que meu/minha <chave> é <valor>"
        m_mem = re.search(
            r"(?:guard[ae]|salv[ae]|lembr[ae]|anot[ae]|grav[ae])\b.*?\bque\s+"
            r"(?:o\s+|a\s+)?(?:meu|minha)\s+([a-zA-ZÀ-ÿ0-9_\s]{2,35}?)\s+"
            r"(?:se\s+chama|é|e)\s+([a-zA-ZÀ-ÿ0-9_.\-@/\s]{2,40})",
            lower,
        )
        if m_mem:
            raw_key = m_mem.group(1).strip()
            raw_val = t[m_mem.start(2) : m_mem.end(2)].split(",")[0].split(".")[0].strip(" !?\"'`")
            # Evita sobrescrever se já foi tratado por namorada/apelido/plataforma
            if raw_key and raw_val and "namorada" not in raw_key and "apelido" not in raw_key:
                rel = re.sub(r"\s+", "_", re.sub(r"^(?:usu[aá]rio\s+(?:do|da|de)\s+)", "", raw_key).strip())
                if rel:
                    self.add_relation("Léo", rel, raw_val, "person", "concept")

        after_edges = {(e.source, e.relation, e.target) for e in self.edges}
        added = len(after_edges - before_edges)
        if added > 0:
            self.save()
        return added

    def ingest_triples(self, triples: list[dict[str, Any]]) -> int:
        """
        Recebe uma lista de triplas estruturadas extraídas autonomamente pela LLM:
        [{"source": "Léo", "relation": "...", "target": "...", "source_category": "...", "target_category": "..."}]
        Valida, limpa e adiciona ao Grafo de Conhecimento, retornando quantas relações novas entraram.
        """
        if not triples:
            return 0

        valid_cats = {"person", "place", "tech", "preference", "activity", "project", "concept"}
        ignored_entities = {
            "", "nada", "nenhum", "nenhuma", "desconhecido", "sim", "não", "nao",
            "hoje", "amanhã", "amanha", "ontem", "agora", "algo", "coisa", "usuario", "usuário",
            "isso", "isto", "aquilo", "ele", "ela", "eles", "elas", "você", "voce", "tudo",
            "slide", "slides", "estudo de caso", "pdf", "arquivo", "arquivos", "link",
            "apresentação", "apresentacao", "tarefa", "tarefas", "resumo", "mensagem",
            "conversa", "pasta", "downloads", "email", "e-mail", "drive", "google drive",
        }
        bad_relations = {
            "ver", "abrir", "ler", "fazer", "criar", "enviar", "mandar", "apagar",
            "deletar", "listar", "buscar", "procurar", "tocar", "pausar", "reiniciar",
            "instalar", "rodar", "executar", "configurar", "conectar", "linkar",
            "apresentou", "perguntou", "disse", "falou", "respondeu", "corrigiu",
        }
        relation_aliases = {
            "mora": "mora_em",
            "vive_em": "mora_em",
            "reside_em": "mora_em",
            "dá_aula_de": "ministra",
            "da_aula_de": "ministra",
            "ensina": "ministra",
            "leciona": "ministra",
            "gosta": "gosta_de",
            "curte": "gosta_de",
            "ama": "gosta_de",
            "odeia": "nao_gosta_de",
            "detesta": "nao_gosta_de",
            "utiliza": "usa",
            "trabalha_com": "usa",
        }
        before_edges = {(e.source, e.relation, e.target) for e in self.edges}
        added = 0

        for item in triples:
            if not isinstance(item, dict):
                continue
            src = self._clean_label(str(item.get("source") or "Léo"))
            rel = str(item.get("relation") or "").strip().lower().replace(" ", "_")
            rel = relation_aliases.get(rel, rel)
            tgt = self._clean_label(str(item.get("target") or ""))
            src_cat = str(item.get("source_category") or "person").strip().lower()
            tgt_cat = str(item.get("target_category") or "concept").strip().lower()

            if not src or not rel or not tgt:
                continue
            if len(src) > 38 or len(tgt) > 42 or len(rel) > 28:
                continue
            if len(src.split()) > 4 or len(tgt.split()) > 4:
                continue
            if src.lower() in ignored_entities or tgt.lower() in ignored_entities or src.lower() == tgt.lower():
                continue
            if rel in bad_relations or any(art in tgt.lower() for art in ("estudo de caso", "slide ", ".pdf")):
                continue
            if src_cat not in valid_cats:
                src_cat = "concept"
            if tgt_cat not in valid_cats:
                tgt_cat = "concept"

            edge = self.add_relation(src, rel, tgt, src_cat, tgt_cat)
            key = (edge.source, edge.relation, edge.target)
            if key not in before_edges:
                before_edges.add(key)
                added += 1

        if added > 0:
            self._cleanup_ontology()
            self.save()
        return added

    def _seed_defaults_if_empty(self) -> None:
        """Fatos iniciais conhecidos sobre o Léo e a Alicia."""
        if self.nodes:
            return
        self.add_relation("Léo", "criador_de", "Alicia", "person", "tech")
        self.add_relation("Léo", "mora_em", "Presidente Epitácio", "person", "place")
        self.add_relation("Léo", "usa_sistema", "Arch Linux", "person", "tech")
        self.add_relation("Léo", "usa_wm", "Hyprland", "person", "tech")
        self.add_relation("Hyprland", "roda_em", "Arch Linux", "tech", "tech")
        self.add_relation("Léo", "estuda", "Sistemas Distribuídos", "person", "activity")
        self.add_relation("Léo", "estuda", "Aprendizado de Máquina", "person", "activity")
        self.add_relation("Alicia", "tem_arquitetura", "Rede Neural Híbrida", "tech", "concept")
        self.add_relation("Alicia", "tem_memoria", "Grafo de Conhecimento", "tech", "concept")
        self.save()

    def _cleanup_ontology(self) -> None:
        """
        Limpa nós duplicados, remove artigos indesejados, nós órfãos e corrige ontologias legadas
        (ex: Léo -> namorada_apelido -> Nat vira Natalia -> apelido -> Nat).
        """
        changed = False

        # 1. Mescla e remove nós espúrios como "a nat", "é nat", "e nat"
        for bad_id in ["a nat", "é nat", "e nat"]:
            if bad_id in self.nodes:
                for edge in self.edges:
                    if edge.source == bad_id:
                        edge.source = "nat"
                    if edge.target == bad_id:
                        edge.target = "nat"
                del self.nodes[bad_id]
                changed = True

        # 2. Corrige ontologia achatada
        new_edges: list[GraphEdge] = []
        for edge in self.edges:
            # Remove ruído conhecido ("email -> ver")
            if edge.relation == "email" and edge.target == "ver":
                changed = True
                continue

            # Normaliza relação tem_namorada -> namorada
            if edge.source == "léo" and edge.relation == "tem_namorada":
                edge.relation = "namorada"
                changed = True

            # Transforma Léo -> namorada_apelido -> Nat em Natalia -> apelido -> Nat
            if edge.source == "léo" and edge.relation in ("namorada_apelido", "apelido_namorada"):
                edge.source = "natalia"
                edge.relation = "apelido"
                changed = True

            # Se Léo tem_namorada aponta para Nat (criado por engano pelo tool call):
            if edge.source == "léo" and edge.target == "nat" and edge.relation == "namorada":
                edge.source = "natalia"
                edge.relation = "apelido"
                changed = True

            # Evita arestas duplicadas
            duplicate = False
            for existing in new_edges:
                if (
                    existing.source == edge.source
                    and existing.target == edge.target
                    and existing.relation == edge.relation
                ):
                    duplicate = True
                    break
            if not duplicate:
                new_edges.append(edge)
            else:
                changed = True

        self.edges = new_edges

        # 3. Remove nós órfãos sem nenhuma aresta conectada (exceto léo e alicia)
        connected_ids = {e.source for e in self.edges} | {e.target for e in self.edges} | {"léo", "alicia"}
        orphan_ids = [nid for nid in list(self.nodes.keys()) if nid not in connected_ids]
        for oid in orphan_ids:
            del self.nodes[oid]
            changed = True

        if changed:
            self.save()

    def save(self) -> None:
        try:
            self.data_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "nodes": [asdict(n) for n in self.nodes.values()],
                "edges": [asdict(e) for e in self.edges],
            }
            with open(self.data_path, "w", encoding="utf-8") as f:
                json.dump(payload, f, ensure_ascii=False, indent=2)
        except Exception:
            pass

    def load(self) -> None:
        self._load()

    def _load(self) -> None:
        if not self.data_path.exists():
            self._seed_defaults_if_empty()
            return
        try:
            with open(self.data_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.nodes = {n["id"]: GraphNode(**n) for n in data.get("nodes", [])}
            self.edges = [GraphEdge(**e) for e in data.get("edges", [])]
            self._cleanup_ontology()
        except Exception:
            self.nodes = {}
            self.edges = []
            self._seed_defaults_if_empty()
