import os

# app.core.config exige DATABASE_URL ao ser importado. Os testes unitarios trocam a sessao
# por SQLite em memoria; os de integracao usam TEST_DATABASE_URL.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or "sqlite://"
os.environ["CMED_AUTO_SYNC"] = "false"
os.environ["ADMIN_API_TOKEN"] = ""
