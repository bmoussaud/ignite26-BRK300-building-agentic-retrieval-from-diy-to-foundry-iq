<a name="start-building"></a>

<p align="center">
<img src="img/banner-ignite-26.png" alt="Microsoft Ignite 2026" width="100%"/>
</p>

# [Microsoft Ignite 2026](https://ignite.microsoft.com)

## 🔥BRK300: Building agentic retrieval: From DIY to Foundry IQ

### Session description

Why does agentic retrieval matter, and what does it take to build it yourself? In this session, we will first code an agent loop that decomposes a question, runs parallel searches, inspects evidence, and decides whether to search again. Then we'll see how Foundry IQ can replace that plumbing with a managed agentic knowledge base. Learn how we made the managed service cheaper, faster, and better, thanks to serverless execution, compression, fine-tuned task-specific models, and built-in ranking.

### 🚀 Getting started

This repository contains everything shown in the session:

- [`python/`](python/): the retrieval agents, each a Microsoft Agent Framework hosted agent in its own folder. The four DIY steps build on each other: `diy-baseline` → `diy-query-planning` → `diy-reflection` → `diy-complexity-routing`. Each step's `main.py` repeats the previous step and adds one capability, so you can diff consecutive steps. The `foundry-iq-mr1-kb`, `foundry-iq-auto`, and `foundry-iq-mr1-search` agents replace the DIY retrieval code with one call to Foundry IQ.
- [`app/`](app/): a FastAPI portal for browsing the knowledge source, querying the Foundry IQ knowledge base, and asking the agents questions.
- [`data/`](data/README.md): the Cocoarynth sample corpus, 55 generated PDFs from a fictional chocolate maker, plus demo questions.
- [`infra/`](infra/) and [`azure.yaml`](azure.yaml): Bicep infrastructure and Azure Developer CLI configuration.

#### Prerequisites

- An [Azure subscription](https://azure.microsoft.com/free/)
- [Azure Developer CLI](https://aka.ms/azure-dev/install), with the AI agents extension for the `azd ai agent` commands:

    ```shell
    azd extension install azure.ai.agents
    ```

- [Python 3.12 or later](https://www.python.org/downloads/)
- [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) with the `containerapp` extension (`az extension add --name containerapp`)
- [uv](https://docs.astral.sh/uv/getting-started/installation/)
- [Git](https://git-scm.com/downloads)

> [!IMPORTANT]
> The resources created by `azd up` incur costs as soon as they're provisioned. Run `azd down` when you're done to delete them.

The portal runs on [Azure Container Apps Express](https://learn.microsoft.com/en-us/azure/container-apps/express-overview#region-availability). Choose a supported region for `AZURE_LOCATION`. The portal scales to zero when idle. If you previously deployed the standard Container App, the Express deployment creates a new app with a new URL and leaves the old resources running.

#### VS Code Dev Container

With Docker and the [Dev Containers extension](https://marketplace.visualstudio.com/items?itemName=ms-vscode-remote.remote-containers), open a fresh clone in VS Code and run **Dev Containers: Reopen in Container**. Use a separate clone if you already have host `.venv` folders: the container creates Linux environments in the same locations.

The container includes Python 3.12, Git, `uv`, Azure CLI with `containerapp`, `azd` with `azure.ai.agents`, the portal and all seven agent environments, and Playwright Chromium. Both `pip` and `uv` use the [Microsoft Package Feed Proxy](https://packagefeedproxy.microsoft.io/pypi/simple), including for the `postprovision` hook. The proxy must be reachable from Docker.

Wait for setup to finish, then run step 2 in the container terminal. Nothing is provisioned automatically. Skip step 3 and the `uv venv && uv pip install uv` line in step 4. The portal port (8000) is forwarded to your host.

#### Steps

1. Clone this repository and open it in a terminal.
2. Sign in to both CLIs and select the same subscription. The provisioner needs permission to assign roles, run ACR builds and deploy and remove Container Apps. The `postprovision` hook runs `scripts/run_ingestion.py` to synchronize the PDFs in Azure, rebuild `cocoarynth-all-index` and create `cocoarynth-kb-all`:

    ```shell
    azd auth login
    az login
    az account set --subscription <subscription-id>
    azd up
    ```

3. Create a virtual environment at the repository root and install the portal and development dependencies:

    ```shell
    python3 -m venv .venv
    .venv/bin/pip install -r requirements-dev.txt
    ```

4. Run one DIY step locally. `azd ai agent run` expects the virtual environment in the step folder:

    ```shell
    cd python/diy-baseline
    uv venv && uv pip install uv
    source .venv/bin/activate
    TZ=UTC azd ai agent run diy-baseline --no-client
    ```

    From a second terminal, ask it a question:

    ```shell
    azd ai agent invoke diy-baseline --local --new-conversation "Which origin won Cocoarynth's September 2026 single-origin bar tasting panel, and what were its flavor notes?"
    ```

    Stop the step before starting the next one, since every step listens on the same local port. [AGENTS.md](AGENTS.md) has a question for each step that shows the capability it adds.

5. To compare all the agents side by side, start them together from the repository root, then start the portal in another terminal and open <http://127.0.0.1:8000/diy-agents>:

    ```shell
    .venv/bin/python -m scripts.run_diy_agents
    ```

    ```shell
    .venv/bin/python -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
    ```

The Foundry IQ agents call knowledge bases that use Microsoft Retriever 1, which needs a search service in a supported region with paid Knowledge Retrieval. The infrastructure creates a Serverless search service in West Central US by default, separate from the models' region; to use another region or a dedicated tier, run `azd env set AZURE_SEARCH_LOCATION <region>` or `azd env set AZURE_SEARCH_SKU standard` before `azd provision`. To point them at your own service and knowledge base, set `FOUNDRY_IQ_KB_ENDPOINT`, `FOUNDRY_IQ_KB_API_KEY`, and `FOUNDRY_IQ_KNOWLEDGE_BASE` before starting the agents. See [AGENTS.md](AGENTS.md) for details and for running the tests.

### Private PDF ingestion

With `DEPLOY_WEB_APP=true` (default), the hook sends only the required Python files, Dockerfile and 55 PDFs to an ACR remote build. A temporary app in the portal's Express environment accepts a short-lived bearer token to sync just the embedded PDFs. The hook removes that app before running the Foundry IQ indexer from your terminal. The tagged image, including the PDFs, remains in the private registry. No local Docker engine or workstation access to Blob is needed.

Blob public network access is **Disabled**. An enforced Network Security Perimeter admits managed identities from the subscription over the public HTTPS endpoint, not a private IP. RBAC still applies. For this demo the portal and uploader share an identity, so the portal can also write and delete files in `cocoarynth`. The public portal still serves the PDFs through its proxy. A local portal or `DEPLOY_WEB_APP=false` ingestion needs a separately authorized network path for direct Blob operations.

When migrating an existing environment, first run `azd provision` with `INGESTION_CHECK_ONLY=true` in the shell. This tests the temporary app with a disposable non-PDF blob and checks Foundry IQ read access without rebuilding. Verify a PDF in the deployed portal and check the existing indexer's Blob access and image projections before continuing. Unset the flag and run `azd hooks run postprovision` to synchronize and rebuild without redeploying the agents. A full run removes obsolete PDFs and rebuilds the demo index even when all 55 PDFs are unchanged.

### Portal agent mode

`DIY_AGENT_MODE=auto` (default) uses local agents in development and Microsoft Foundry hosted agents when `RUNNING_IN_PRODUCTION=true` (Container Apps). The badge on `/diy-agents` identifies the target. There is no automatic failover.

- `local`: start `python -m scripts.run_diy_agents`. The portal calls `DIY_AGENT_HOST` (default `http://127.0.0.1`) on ports 8091–8097.
- `foundry`: skip the local agents. To use deployed agents from a local portal, set `$env:DIY_AGENT_MODE="foundry"` in PowerShell before starting Uvicorn. The portal uses the selected azd environment's `AZURE_AI_PROJECT_ENDPOINT` and azd identity, or the app's managed identity in Container Apps. Agent names must match the services in `azure.yaml`. Each question starts a fresh request and can incur charges.

The portal identity needs Foundry User on the project. The agents' own identities need Search Index Data Reader on the Foundry IQ service. The two knowledge base agents also use Reader on that service to load the definition. Only the complexity classifier gets Foundry User on the **account** for Decision-1. This broader role includes key access; use a dedicated demo account.

On a new deployment, agent identity IDs are available in azd **after** deploying the agents. Reapply the infrastructure with these IDs to grant access (the full `azd provision` hook also rebuilds the index), or deploy only `infra/agent-access.bicep` with the service, account and project names and the principal IDs grouped as in `infra/main.parameters.json`. Deployment status is cached for up to 60 seconds; an active agent can still fail to access its data.

### 🎯 Learning outcomes

By the end of this session, you will be able to:

- Build a DIY agentic retrieval loop with Microsoft Agent Framework that decomposes a question, runs parallel hybrid searches, and reflects on the evidence to decide whether to search again.
- Route questions by complexity, sending simple questions to a single search and multi-hop questions to the agentic loop.
- Replace DIY retrieval plumbing with a Foundry IQ knowledge base, and compare the cost, latency, and answer quality of DIY and managed agentic retrieval.

### 💻 Technologies used

- Foundry IQ (knowledge sources, knowledge bases, and agentic retrieval)
- Microsoft Foundry hosted agents
- Microsoft Agent Framework (Python)
- Microsoft Retriever 1
- Microsoft-Decision-1
- Azure OpenAI models: gpt-5.5 and text-embedding-3-large
- Azure Content Understanding
- Azure Blob Storage
- Azure Developer CLI and Bicep

### 📚 Continue your learning

Pick your next step based on your learning style:

| Resource | What you'll get |
|----------|-----------------|
| **[Get started with Foundry IQ](https://aka.ms/FoundryIQ)** | Overview of building agentic knowledge bases with Foundry IQ |
| **[Microsoft Retriever 1 evaluations](https://aka.ms/FoundryIQ-Retriever1-Evals)** | Blog post about microsoft-retriever-1 and how it was evaluated |
| **[Ignite 2026 Next Steps](https://aka.ms/ignite26-next-steps)** | Additional session repos and materials from Microsoft Ignite 2026 |
| **[Microsoft AI Skills Navigator](https://aka.ms/ignite26-asn)** | Discover AI skills, learning paths, and resources for your next step |
| **[Microsoft Learn](https://aka.ms/ignite26-learn)** | Official documentation and guided learning paths on these topics |
| **[Microsoft Foundry Community](https://aka.ms/MicrosoftFoundryDiscord-Ignite26)** | Connect with other learners and experts in our Discord community |

### 🌟 Microsoft Learn MCP Server

The Microsoft Learn MCP Server gives your AI agent direct access to Microsoft's official documentation — grounded, up-to-date answers about the topics in this session.

**GitHub Copilot CLI** — Install with:

```shell
copilot plugin install microsoftdocs/mcp
```

**VS Code** — One-click install:  
[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_Microsoft_Learn_MCP-0098FF?style=flat-square&logo=visualstudiocode&logoColor=white)](https://vscode.dev/redirect/mcp/install?name=microsoft-learn&config=%7B%22type%22%3A%22http%22%2C%22url%22%3A%22https%3A%2F%2Flearn.microsoft.com%2Fapi%2Fmcp%22%7D)

For more information, visit the [Learn MCP Server repo](https://aka.ms/learnmcp).

### 👥 Content owners

<table>
<tr>
    <td align="center"><a href="http://github.com/pamelafox">
        <img src="https://github.com/pamelafox.png" width="100px;" alt="Pamela Fox"/><br />
        <sub><b>Pamela Fox</b></sub></a><br />
            <a href="https://github.com/pamelafox" title="talk">📢</a>
    </td>
    <td align="center"><a href="http://github.com/mattgotteiner">
        <img src="https://github.com/mattgotteiner.png" width="100px;" alt="Matt Gotteiner"/><br />
        <sub><b>Matt Gotteiner</b></sub></a><br />
            <a href="https://github.com/mattgotteiner" title="talk">📢</a>
    </td>
</tr></table>

### ⚖️ Trademarks

This project may contain trademarks or logos for projects, products, or services. Authorized use of Microsoft trademarks or logos is subject to and must follow [Microsoft's Trademark & Brand Guidelines](https://www.microsoft.com/legal/intellectualproperty/trademarks/usage/general). Use of Microsoft trademarks or logos in modified versions of this project must not cause confusion or imply Microsoft sponsorship.

Any use of third-party trademarks or logos are subject to those third-party's policies.
