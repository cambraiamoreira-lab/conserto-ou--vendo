# CONSERTO OU VENDO? - VERSÃO 1
# Compara consertar o carro com vender como está, usando o preço médio da tabela FIPE.
# Não usa IA, não exige chaves e não grava nada em arquivo ou banco de dados.

import re
import secrets
import threading
import time
from html import escape

import requests
import streamlit as st

st.set_page_config(page_title="Conserto ou vendo?", page_icon="⚖️", layout="centered")

# ------------------------------------------------------------
# 1. CONFIGURAÇÕES
# ------------------------------------------------------------
ROXO = "#3A2D78"
ROXO_CLARO = "#EFECFA"
TINTA = "#1A1438"
LARANJA = "#FF9F45"
LARANJA_CLARO = "#FFE9D3"
CINZA_TEXTO = "#4F4870"
CINZA_BORDA = "#78719A"
MINUTOS_RASCUNHO = 30
QUASE_EMPATE = 0.03  # diferença de até 3% do valor do carro conta como empate

DESCONTOS = [0, 5, 10]
MARCAS_COMUNS = ["Fiat", "GM - Chevrolet", "VW - VolksWagen", "Ford", "Hyundai", "Toyota",
                 "Honda", "Renault", "Jeep", "Nissan", "Peugeot", "Citroën"]

# ------------------------------------------------------------
# 2. CONSULTA DE PREÇOS (dois endereços; se os dois falharem, a pessoa digita)
# ------------------------------------------------------------
API_NOVA = "https://fipe.parallelum.com.br/api/v2/cars/brands"
API_ANTIGA = "https://parallelum.com.br/fipe/api/v1/carros/marcas"


class SemConsulta(Exception):
    """A tabela de preços não respondeu."""


@st.cache_resource
def pausas():
    """Endereços que falharam há pouco, para não fazer a pessoa esperar de novo."""
    return {}


def token_opcional():
    try:
        return st.secrets.get("FIPE_TOKEN", "")
    except Exception:
        return ""


def baixar(base, caminho):
    if pausas().get(base, 0) > time.time():
        raise SemConsulta
    cabecalho = {"Accept": "application/json", "User-Agent": "ConsertoOuVendo/1.0"}
    if base == API_NOVA and token_opcional():
        cabecalho["X-Subscription-Token"] = token_opcional()
    try:
        resposta = requests.get(base + caminho, headers=cabecalho, timeout=7)
        resposta.raise_for_status()
        return resposta.json()
    except (requests.RequestException, ValueError) as erro:
        pausas()[base] = time.time() + 120
        raise SemConsulta from erro


def consultar(novo, antigo, ler_novo, ler_antigo):
    for base, caminho, ler in ((API_NOVA, novo, ler_novo), (API_ANTIGA, antigo, ler_antigo)):
        try:
            resultado = ler(baixar(base, caminho))
            if resultado:
                return resultado
        except (SemConsulta, KeyError, TypeError, ValueError, AttributeError):
            continue
    raise SemConsulta


def lista_nova(dados):
    return {str(i["code"]): str(i["name"]).strip() for i in dados}


def lista_antiga(dados):
    if isinstance(dados, dict):
        dados = dados["modelos"]
    return {str(i["codigo"]): str(i["nome"]).strip() for i in dados}


@st.cache_data(ttl=86400, show_spinner=False)
def buscar_marcas():
    marcas = consultar("", "", lista_nova, lista_antiga)
    ordem = {nome.lower(): n for n, nome in enumerate(MARCAS_COMUNS)}
    return dict(sorted(marcas.items(),
                       key=lambda m: (ordem.get(m[1].lower(), 99), m[1].lower())))


@st.cache_data(ttl=86400, show_spinner=False)
def buscar_modelos(marca):
    return consultar(f"/{marca}/models", f"/{marca}/modelos", lista_nova, lista_antiga)


@st.cache_data(ttl=86400, show_spinner=False)
def buscar_anos(marca, modelo):
    anos = consultar(f"/{marca}/models/{modelo}/years", f"/{marca}/modelos/{modelo}/anos",
                     lista_nova, lista_antiga)
    # 32000 é o código da tabela para carro zero km
    return {c: n.replace("32000", "Zero km") for c, n in anos.items()}


@st.cache_data(ttl=86400, show_spinner=False)
def buscar_preco(marca, modelo, ano):
    valor, mes = consultar(
        f"/{marca}/models/{modelo}/years/{ano}", f"/{marca}/modelos/{modelo}/anos/{ano}",
        lambda d: (ler_valor(d["price"]), d["referenceMonth"].strip()),
        lambda d: (ler_valor(d["Valor"]), d["MesReferencia"].strip()),
    )
    if not valor:
        raise SemConsulta
    return valor, mes


# ------------------------------------------------------------
# 3. MEMÓRIA DO APP
# ------------------------------------------------------------
def dados_vazios():
    return {"marca": None, "modelo": None, "ano": None, "manual": False, "valor_digitado": "",
            "nome": "", "preco": 0.0, "conserto": "", "oferta": "", "desconto": 2}


@st.cache_resource
def rascunhos():
    """Guarda as respostas por pouco tempo, caso o celular recarregue a página."""
    return {}


def guardar_rascunho():
    codigo = st.session_state.get("rascunho")
    if not codigo:
        codigo = secrets.token_urlsafe(16)
        st.session_state.rascunho = codigo
        limpeza = threading.Timer(MINUTOS_RASCUNHO * 60, rascunhos().pop, args=(codigo, None))
        limpeza.daemon = True
        limpeza.start()
        st.session_state.rascunho_ate = time.time() + MINUTOS_RASCUNHO * 60
    if time.time() < st.session_state.rascunho_ate:
        rascunhos()[codigo] = {"etapa": st.session_state.etapa, "dados": st.session_state.dados,
                               "ate": st.session_state.rascunho_ate}
        st.query_params["r"] = codigo


def apagar_rascunho():
    rascunhos().pop(st.session_state.pop("rascunho", None), None)
    if "r" in st.query_params:
        del st.query_params["r"]


def iniciar_memoria():
    if "etapa" in st.session_state:
        return
    st.session_state.etapa = "inicio"
    st.session_state.dados = dados_vazios()
    st.session_state.contador = 0
    codigo = st.query_params.get("r")
    salvo = rascunhos().get(codigo) if codigo else None
    if salvo:
        st.session_state.etapa = salvo["etapa"]
        st.session_state.dados = salvo["dados"]
        st.session_state.rascunho = codigo
        st.session_state.rascunho_ate = salvo["ate"]
    elif codigo:
        del st.query_params["r"]


def ir_para(etapa):
    st.session_state.etapa = etapa
    st.session_state.contador += 1
    if etapa == "inicio":
        apagar_rascunho()
    st.rerun()


def recomecar():
    st.session_state.dados = dados_vazios()
    for chave in [c for c in st.session_state if str(c).startswith("carro_")]:
        del st.session_state[chave]
    ir_para("inicio")


# ------------------------------------------------------------
# 4. CONTAS
# ------------------------------------------------------------
def reais(valor):
    texto = f"{abs(round(valor)):,}".replace(",", ".")
    return ("−" if round(valor) < 0 else "") + "R$\u00a0" + texto


def ler_valor(texto):
    """Entende 8000, 8.000 e 8.000,50. Devolve None se não for um valor."""
    texto = re.sub(r"[R$\s]", "", texto or "")
    if not texto:
        return 0.0
    if "," in texto or re.fullmatch(r"\d{1,3}(\.\d{3})+", texto):
        texto = texto.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"\d{1,8}(\.\d{1,2})?", texto):
        return None
    return float(texto)


def fazer_conta(preco, desconto, conserto, oferta):
    """oferta = 0 quer dizer que ainda não houve proposta pelo carro como está."""
    venda = preco * (1 - desconto / 100)
    sobra = venda - conserto
    conta = {"sobra": sobra, "peso": round(conserto / preco * 100)}
    if not oferta:
        conta["limite_nome"] = "Oferta mínima pelo carro como está"
        if sobra > 0:
            conta["titulo"] = f"Só venda como está por mais de {reais(sobra)}"
            conta["explica"] = "Abaixo disso, consertar e vender deixa mais dinheiro com você."
            conta["limite"] = reais(sobra)
            conta["limite_texto"] = "Use este número quando alguém fizer uma proposta."
        else:
            conta["titulo"] = "O conserto custa mais do que você receberia na venda"
            conta["explica"] = "Pelo dinheiro, qualquer oferta pelo carro como está já é melhor."
            conta["limite"] = "Qualquer valor"
            conta["limite_texto"] = "Peça propostas a mais de um comprador antes de decidir."
        return conta
    diferenca, teto = sobra - oferta, venda - oferta
    if abs(diferenca) <= preco * QUASE_EMPATE:
        conta["titulo"] = "Deu quase empate"
        detalhe = f"A diferença é de só {reais(abs(diferenca))}. " if round(diferenca) else ""
        conta["explica"] = detalhe + ("Vender como está é mais rápido e não tem risco de "
                                      "surpresa na oficina.")
    elif diferenca > 0:
        conta["titulo"] = "Consertar compensa"
        conta["explica"] = (f"Consertando e vendendo, sobram {reais(diferenca)} a mais do que "
                            "na oferta que você recebeu.")
    else:
        conta["titulo"] = "Vender como está compensa"
        conta["explica"] = (f"Aceitando a oferta, sobram {reais(-diferenca)} a mais do que "
                            "consertando para vender.")
    conta["limite_nome"] = "Teto do conserto"
    if teto > 0:
        conta["limite"] = reais(teto)
        conta["limite_texto"] = "Se a oficina cobrar mais que isso, vender como está rende mais."
    else:
        conta["limite"] = "R$ 0"
        conta["limite_texto"] = "A oferta já cobre o preço do carro consertado. Confira se ela é séria."
    return conta


# ------------------------------------------------------------
# 5. APARÊNCIA
# ------------------------------------------------------------
def aplicar_visual():
    escura = st.session_state.etapa == "inicio"
    fundo = ROXO if escura else "#FFFFFF"
    letra = "#FFFFFF" if escura else TINTA
    st.markdown(f"""<style>
@import url('https://fonts.googleapis.com/css2?family=Barlow:wght@400;500;600;700;800&display=swap');
:root {{ color-scheme: light; }}
.stApp {{ background: {fundo} !important; color: {letra} !important; }}
.stApp p, .stApp label, .stApp input, .stApp button, .bloco,
[data-baseweb="popover"] li {{ font-family: Barlow, sans-serif !important; }}
header[data-testid="stHeader"] {{ background: transparent !important; }}
header[data-testid="stHeader"], header[data-testid="stHeader"] * {{ pointer-events: none !important; }}
header[data-testid="stHeader"] button, header[data-testid="stHeader"] button * {{ pointer-events: auto !important; }}
[data-testid="stMainBlockContainer"] {{ max-width: 480px; padding: 3.2rem 1.4rem 3rem; }}
[data-testid="stHeaderActionElements"], [data-testid="InputInstructions"] {{ display: none !important; }}
[data-testid="stForm"] {{ border: 0 !important; padding: 0 !important; }}
/* Campos */
[data-testid="stWidgetLabel"] p {{ color: {letra} !important; font-size: 1.05rem !important; font-weight: 600 !important; }}
.stApp input {{
    font-size: 17px !important; color: {TINTA} !important;
    -webkit-text-fill-color: {TINTA} !important; background: #FFFFFF !important;
}}
.stApp input::placeholder {{ color: #69628A !important; -webkit-text-fill-color: #69628A !important; }}
.stApp [data-testid="stTextInput"] input {{ min-height: 50px; font-weight: 600; }}
.stApp [data-baseweb="input"], .stApp [data-baseweb="base-input"], .stApp [data-baseweb="select"] > div,
[data-testid="stSelectbox"] [role="group"], [data-testid="stSelectbox"] button {{
    background: #FFFFFF !important; color: {TINTA} !important; border-color: {CINZA_BORDA} !important;
}}
[data-testid="stSelectbox"] button {{ border: 0 !important; }}
[data-testid="stSelectbox"] svg {{ color: {TINTA} !important; }}
/* Opções em cartões */
[role="radiogroup"] {{ gap: 8px !important; width: 100%; }}
[data-testid="stElementContainer"]:has([data-testid="stRadio"]), [data-testid="stRadio"], [data-testid="stRadio"] > div,
[role="radiogroup"] > div {{ width: 100% !important; }}
[role="radiogroup"] label {{
    width: 100%; margin: 0 !important; padding: 10px 14px !important; min-height: 48px;
    border: 2px solid #CFC9E6; border-radius: 10px; align-items: center; background: #FFFFFF;
}}
[role="radiogroup"] label:has(input:checked) {{ border-color: {ROXO}; background: {ROXO_CLARO}; }}
[role="radiogroup"] label p {{ color: {TINTA} !important; font-weight: 600; font-size: 1rem; }}
[role="radiogroup"] label div:has(+ [data-testid="stMarkdownContainer"]) {{ display: none !important; }}
/* Botões */
div.stButton, [data-testid="stFormSubmitButton"], [data-testid="stElementContainer"]:has(div.stButton),
[data-testid="stElementContainer"]:has([data-testid="stFormSubmitButton"]) {{ width: 100% !important; }}
div.stButton button, [data-testid="stFormSubmitButton"] button {{
    width: 100% !important; min-height: 54px; border-radius: 10px !important;
    background: transparent !important; border: 2px solid {letra} !important;
}}
div.stButton button p, [data-testid="stFormSubmitButton"] button p {{
    font-size: 1.12rem !important; font-weight: 700 !important; color: {letra} !important;
}}
.stApp div button[data-testid="stBaseButton-primary"], .stApp div button[data-testid="stBaseButton-primaryFormSubmit"] {{
    background: {LARANJA} !important; border-color: {LARANJA} !important;
}}
.stApp div button[data-testid="stBaseButton-primary"] p, .stApp div button[data-testid="stBaseButton-primaryFormSubmit"] p {{
    color: {TINTA} !important;
}}
.stApp div button[data-testid="stBaseButton-tertiary"] {{ border: 0 !important; min-height: 44px; }}
.stApp div button[data-testid="stBaseButton-tertiary"] p {{
    color: {ROXO} !important; font-size: 1rem !important; font-weight: 600 !important; text-decoration: underline;
}}
/* Peças do app */
[data-testid="stMarkdownContainer"]:has(> .bloco) {{ margin-bottom: 0 !important; }}
.titulo {{ font-size: 1.9rem; line-height: 1.1; font-weight: 800; margin: 4px 0 6px; }}
.titulo.grande {{ font-size: 2.5rem; line-height: 1.05; }}
.texto {{ font-size: 1.15rem; line-height: 1.42; }}
.miudo {{ font-size: 0.92rem; line-height: 1.4; color: {'#E6E1FA' if escura else CINZA_TEXTO}; }}
.barra {{ display: flex; gap: 6px; }}
.barra div {{ flex: 1; height: 7px; border-radius: 4px; background: #E4E1F0; }}
.barra .feita {{ background: {ROXO}; }}
.preco {{ background: {ROXO_CLARO}; color: {TINTA}; border-radius: 12px; padding: 14px 18px; line-height: 1.35; overflow-wrap: anywhere; }}
.preco b {{ display: block; font-size: 2rem; line-height: 1.2; font-weight: 800; }}
.aviso {{ background: {LARANJA_CLARO}; color: {TINTA}; border-radius: 10px; padding: 12px 14px; line-height: 1.4; }}
.veredito {{ background: {ROXO}; color: #FFFFFF; border-radius: 14px; padding: 20px; font-size: 1.05rem; line-height: 1.4; }}
.veredito b {{ display: block; font-size: 1.85rem; line-height: 1.1; font-weight: 800; margin-bottom: 8px; }}
.sub {{ font-size: 1.12rem; font-weight: 700; margin: 8px 0 2px; }}
.linha {{ display: flex; justify-content: space-between; align-items: baseline; gap: 8px; }}
.linha b {{ font-size: 1.25rem; font-weight: 800; white-space: nowrap; }}
.trilho {{ height: 14px; border-radius: 7px; background: #E4E1F0; margin: 5px 0 6px; }}
.trilho div {{ height: 14px; border-radius: 7px; }}
.limite {{ background: {LARANJA_CLARO}; color: {TINTA}; border-radius: 12px; padding: 14px 16px; line-height: 1.38; }}
.limite b {{ display: block; font-size: 1.85rem; line-height: 1.2; font-weight: 800; }}
</style>""", unsafe_allow_html=True)


def limpo(texto):
    return escape(str(texto)).replace("$", "&#36;")


def bloco(classe, conteudo):
    st.markdown(f'<div class="bloco {classe}">{conteudo}</div>', unsafe_allow_html=True)


def barra(feitas):
    bloco("barra", "".join(f'<div class="{"feita" if n < feitas else ""}"></div>' for n in range(2)))


def ajudante_da_tela():
    """Abre cada etapa no topo e protege a digitação se a internet oscilar."""
    codigo = f"""<script>
        const pagina = window.parent.document;
        if (pagina.body.dataset.tela !== "{st.session_state.contador}") {{
            pagina.body.dataset.tela = "{st.session_state.contador}";
            [pagina.querySelector('[data-testid="stMain"]'), pagina.documentElement, pagina.body]
                .forEach((alvo) => {{ if (alvo) alvo.scrollTop = 0; }});
        }}
        const teclado = () => pagina.querySelectorAll('input[aria-label*="(R$)"]')
            .forEach((c) => {{ c.inputMode = "decimal"; }});
        teclado();
        new MutationObserver((mudancas) => {{
            mudancas.forEach((m) => {{
                if (m.type === "attributes" && m.target.matches("input") && m.target.disabled)
                    m.target.disabled = false;
            }});
            teclado();
        }}).observe(pagina.body, {{ subtree: true, childList: true, attributes: true, attributeFilter: ["disabled"] }});
        </script>"""
    if hasattr(st, "iframe"):
        st.iframe(codigo, height=1)
    else:
        import streamlit.components.v1 as componentes
        componentes.html(codigo, height=1)


# ------------------------------------------------------------
# 6. TELAS
# ------------------------------------------------------------
BALANCA = f"""<svg viewBox="0 0 342 214" width="100%" role="img" aria-label="Balança com um carro de um lado e uma chave de oficina do outro">
<rect x="166" y="40" width="10" height="160" fill="#FFFFFF"/><rect x="116" y="200" width="110" height="10" rx="3" fill="#FFFFFF"/>
<path d="M62 62 L280 38 L281 48 L63 72 Z" fill="{LARANJA}"/><circle cx="171" cy="50" r="11" fill="{LARANJA}"/>
<path d="M66 68 L22 146 M66 68 L110 146 M276 44 L236 118 M276 44 L316 118" stroke="#CFC8F2" stroke-width="3" fill="none"/>
<path d="M12 146 H120 Q112 164 66 164 Q20 164 12 146 Z" fill="#CFC8F2"/><path d="M226 118 H326 Q318 136 276 136 Q234 136 226 118 Z" fill="#CFC8F2"/>
<path d="M26 138 V126 Q26 120 34 119 L48 117 L60 104 H86 L98 118 Q108 119 108 127 V138 Z" fill="#FFFFFF"/>
<circle cx="45" cy="138" r="8" fill="{TINTA}"/><circle cx="90" cy="138" r="8" fill="{TINTA}"/>
<path d="M246 112 L280 78 A14 14 0 0 1 296 62 L288 72 L295 80 L306 72 A14 14 0 0 1 289 87 L255 118 Z" fill="#FFFFFF"/>
</svg>"""


def tela_inicio():
    bloco("", BALANCA.replace("\n", ""))
    bloco("titulo grande", "Vale a pena consertar?")
    bloco("texto", "Antes de dizer “pode fazer”, veja se sobra mais dinheiro consertando "
                   "ou vendendo o carro como está.")
    if st.button("Fazer a conta", type="primary"):
        ir_para("carro")
    bloco("miudo", "Sem cadastro. O app não grava seus dados: o rascunho some em até "
                   f"{MINUTOS_RASCUNHO} minutos.")


def escolher(rotulo, opcoes, chave, atual, dica):
    """Lista em que dá para digitar e procurar. Lembra a escolha ao voltar."""
    codigos = list(opcoes)
    if chave not in st.session_state and atual in opcoes:
        st.session_state[chave] = atual
    return st.selectbox(rotulo, codigos, index=None, key=chave, placeholder=dica,
                        format_func=lambda c: opcoes.get(c, c))


def carro_pela_tabela():
    d = st.session_state.dados
    marcas = buscar_marcas()
    marca = escolher("Marca", marcas, "carro_marca", d["marca"], "Toque para escolher")
    if marca != d["marca"]:
        d.update(marca=marca, modelo=None, ano=None)
    if not marca:
        return
    with st.spinner("Buscando os modelos..."):
        modelos = buscar_modelos(marca)
    modelo = escolher("Modelo", modelos, f"carro_modelo_{marca}", d["modelo"],
                      "Toque e digite o nome")
    if modelo != d["modelo"]:
        d.update(modelo=modelo, ano=None)
    if not modelo:
        bloco("miudo", "Digite o nome e o motor, como “onix 1.0”. A versão está no documento do carro.")
        return
    with st.spinner("Buscando os anos..."):
        anos = buscar_anos(marca, modelo)
    ano = escolher("Ano do modelo", anos, f"carro_ano_{marca}_{modelo}", d["ano"], "Toque para escolher")
    d["ano"] = ano
    if not ano:
        return
    with st.spinner("Buscando o preço..."):
        preco, mes = buscar_preco(marca, modelo, ano)
    bloco("preco", f"Preço médio na tabela FIPE<b>{limpo(reais(preco))}</b>Referência: {limpo(mes)}")
    if st.button("Continuar", type="primary"):
        d.update(preco=preco, nome=f"{modelos[modelo]}, {anos[ano]}")
        ir_para("valores")


def carro_digitado():
    d = st.session_state.dados
    with st.form("form_digitado", enter_to_submit=False):
        valor = st.text_input("Quanto vale um igual, funcionando? (R$)", value=d["valor_digitado"],
                              max_chars=14, placeholder="Ex.: 25.000")
        seguir = st.form_submit_button("Continuar", type="primary")
    bloco("miudo", "Dica: veja o preço em anúncios de carros iguais ao seu, do mesmo ano.")
    if seguir:
        d["valor_digitado"] = valor.strip()
        lido = ler_valor(valor)
        if not lido or lido < 500:
            st.error("Digite o valor do carro. Exemplo: 25.000")
        else:
            d.update(preco=lido, nome="")
            ir_para("valores")


def tela_carro():
    d = st.session_state.dados
    barra(1)
    bloco("titulo", "Qual é o carro?")
    fora_do_ar = False
    if not d["manual"]:
        try:
            carro_pela_tabela()
        except SemConsulta:
            fora_do_ar = True
            bloco("aviso", "A tabela de preços não respondeu agora. Sem problema: digite o valor do carro.")
    if d["manual"] or fora_do_ar:
        carro_digitado()
    if d["manual"]:
        if st.button("Procurar na tabela FIPE", type="tertiary"):
            d["manual"] = False
            st.rerun()
    elif not fora_do_ar:
        if st.button("Não achei meu carro, quero digitar o valor", type="tertiary"):
            d["manual"] = True
            st.rerun()
    if st.button("Voltar"):
        ir_para("inicio")


def tela_valores():
    d = st.session_state.dados
    barra(2)
    bloco("titulo", "Agora, os valores")
    if d["nome"]:
        bloco("miudo", limpo(d["nome"]))
    nomes = ["Pelo preço cheio", "5% abaixo", "10% abaixo"]
    with st.form("form_valores", enter_to_submit=False):
        conserto = st.text_input("Quanto a oficina pediu? (R$)", value=d["conserto"],
                                 max_chars=14, placeholder="Ex.: 8.000")
        oferta = st.text_input("Quanto ofereceram pelo carro como está? (R$)", value=d["oferta"],
                               max_chars=14, placeholder="Deixe vazio se ninguém ofereceu")
        desconto = st.radio(
            "Consertado, por quanto você venderia?", range(len(DESCONTOS)), index=d["desconto"],
            format_func=lambda n: f"{nomes[n]}: " + reais(d["preco"] * (1 - DESCONTOS[n] / 100)).replace("$", "\\$"),
        )
        seguir = st.form_submit_button("Ver resultado", type="primary")
    if seguir:
        d.update(conserto=conserto.strip(), oferta=oferta.strip(), desconto=desconto)
        problemas = []
        if not ler_valor(conserto):
            problemas.append("o valor da oficina (exemplo: 8.000)")
        if ler_valor(oferta) is None:
            problemas.append("o valor da oferta (exemplo: 14.000)")
        if problemas:
            st.error("Falta conferir: " + " e ".join(problemas) + ".")
        else:
            ir_para("resultado")
    if st.button("Voltar"):
        ir_para("carro")


def tela_resultado():
    d = st.session_state.dados
    oferta = ler_valor(d["oferta"])
    conta = fazer_conta(d["preco"], DESCONTOS[d["desconto"]], ler_valor(d["conserto"]), oferta)
    bloco("veredito", f"<b>{limpo(conta['titulo'])}</b>{limpo(conta['explica'])}")
    caminhos = [("Consertar e vender", conta["sobra"], ROXO)]
    if oferta:
        caminhos.append(("Vender como está", oferta, "#E07A1F"))
    maior = max([v for _, v, _ in caminhos] + [d["preco"] * (1 - DESCONTOS[d["desconto"]] / 100)])
    bloco("sub", "Quanto sobra no seu bolso")
    for nome, valor, cor in caminhos:
        largura = max(0, min(100, valor / maior * 100))
        bloco("", f'<div class="linha"><span>{nome}</span><b>{limpo(reais(valor))}</b></div>'
                  f'<div class="trilho"><div style="width: {largura:.1f}%; background: {cor}"></div></div>')
    bloco("limite", f"{conta['limite_nome']}<b>{limpo(conta['limite'])}</b>{limpo(conta['limite_texto'])}")
    bloco("sub", "E se eu consertar e ficar com ele?")
    bloco("", f"O conserto custa {conta['peso']}% do que o carro vale. "
              "Peça garantia por escrito antes de aprovar.")
    bloco("miudo", "É uma estimativa: a FIPE é um preço médio. Dívidas do carro e outros defeitos "
                   "não entram na conta. Ao vender, conte ao comprador o defeito que o carro tem.")
    if st.button("Mudar valores", type="primary"):
        ir_para("valores")
    if st.button("Outro carro"):
        recomecar()


# ------------------------------------------------------------
# 7. INÍCIO DO APP
# ------------------------------------------------------------
iniciar_memoria()
aplicar_visual()
{
    "inicio": tela_inicio,
    "carro": tela_carro,
    "valores": tela_valores,
    "resultado": tela_resultado,
}[st.session_state.etapa]()
if st.session_state.etapa != "inicio":
    guardar_rascunho()
ajudante_da_tela()








