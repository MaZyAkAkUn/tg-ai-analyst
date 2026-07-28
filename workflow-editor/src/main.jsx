import React, { useCallback, useEffect, useMemo, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  addEdge,
  Background,
  Controls,
  Handle,
  MiniMap,
  Position,
  ReactFlow,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
} from "@xyflow/react";
import "@xyflow/react/dist/style.css";
import "./styles.css";

const COLORS = {
  message_collection: "#4ca6ff",
  analysis_collection: "#b388ff",
  report_document: "#9cff57",
};
const ENTITY_LABELS = {
  message_collection: "Messages",
  analysis_collection: "Analytical findings",
  report_document: "Report",
};

function edgeVisual(kind) {
  const color = COLORS[kind] || "#8493a1";
  return {
    label: ENTITY_LABELS[kind] || kind,
    style: {stroke: color, strokeWidth: 1.7},
    labelStyle: {fill: color, fontSize: 9, fontWeight: 700},
    labelBgStyle: {fill: "#0b1116", fillOpacity: 0.96},
    labelBgPadding: [5, 3],
    labelBgBorderRadius: 4,
  };
}

async function api(path, options = {}) {
  const response = await fetch(path, {
    ...options,
    headers: {"Content-Type": "application/json", ...(options.headers || {})},
  });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      const body = await response.json();
      message = body.detail || message;
    } catch {
      message = (await response.text()) || message;
    }
    throw new Error(message);
  }
  return response.status === 204 ? null : response.json();
}

function PipelineNode({data, selected}) {
  const spec = data.spec || {};
  const color = COLORS[spec.output_kind] || "#8493a1";
  return (
    <div className={`flow-node ${selected ? "selected" : ""}`} style={{"--node-color": color}}>
      {spec.input_kind && (
        <Handle type="target" position={Position.Left} id={spec.input_port || "input"} />
      )}
      <small>{data.category || "node"}</small>
      {data.nodeType === "telegram_source" && data.sourceIdentity && (
        <div className="source-identity">
          {data.sourceIdentity.avatar_data_url
            ? <img src={data.sourceIdentity.avatar_data_url} alt="" />
            : <span>{(data.sourceIdentity.chat_title || "T").slice(0, 1)}</span>}
          <div>
            <b>{data.sourceIdentity.chat_title}</b>
            <i>{data.sourceIdentity.chat_username ? `@${data.sourceIdentity.chat_username}` : data.sourceIdentity.chat_kind}</i>
          </div>
        </div>
      )}
      <strong>{data.label || data.nodeType}</strong>
      <span>{data.nodeType}</span>
      <em>{spec.input_kind || "source"} → {spec.output_kind}</em>
      <Handle type="source" position={Position.Right} id={spec.output_port || "output"} />
    </div>
  );
}

const nodeTypes = {pipeline: PipelineNode};

function LimitEditor({
  label,
  flag,
  value,
  valueLabel,
  min,
  max,
  fallback,
  disabled,
  onChange,
}) {
  const mode = flag === true ? "limit" : flag === false ? "unlimited" : "inherit";
  return (
    <div className="config-block">
      <label>{label}
        <select
          value={mode}
          disabled={disabled}
          onChange={(event) => {
            const next = event.target.value;
            onChange({
              flag: next === "inherit" ? undefined : next === "limit",
              value: next === "limit" ? (value || fallback) : undefined,
            });
          }}
        >
          <option value="inherit">Успадкувати</option>
          <option value="limit">Власний ліміт</option>
          <option value="unlimited">Без ліміту</option>
        </select>
      </label>
      {mode === "limit" && (
        <label>{valueLabel}
          <input
            type="number"
            min={min}
            max={max}
            value={value || fallback}
            disabled={disabled}
            onChange={(event) => onChange({flag: true, value: Number(event.target.value)})}
          />
        </label>
      )}
    </div>
  );
}

function OptionalNumber({
  label,
  value,
  min,
  max,
  step = "1",
  placeholder = "Із профілю",
  disabled,
  onChange,
}) {
  return (
    <label>{label}
      <input
        type="number"
        min={min}
        max={max}
        step={step}
        value={value ?? ""}
        placeholder={placeholder}
        disabled={disabled}
        onChange={(event) => onChange(event.target.value === "" ? undefined : Number(event.target.value))}
      />
    </label>
  );
}

function ContextOptionEditor({label, value, disabled, onChange}) {
  const mode = value === true ? "include" : value === false ? "exclude" : "inherit";
  return (
    <label>{label}
      <select
        value={mode}
        disabled={disabled}
        onChange={(event) => {
          const next = event.target.value;
          onChange(next === "inherit" ? undefined : next === "include");
        }}
      >
        <option value="inherit">Із профілю</option>
        <option value="include">Включати</option>
        <option value="exclude">Не включати</option>
      </select>
    </label>
  );
}

function definitionToGraph(workflow, catalog, imports = []) {
  const positions = workflow.layout || {};
  const nodes = workflow.definition.nodes.map((node, index) => {
    const spec = catalog.find((item) => item.type === node.type) || {};
    const sourceIdentity = node.type === "telegram_source"
      ? imports.find((item) => item.id === node.config?.import_id) || null
      : null;
    return {
      id: node.id,
      type: "pipeline",
      position: positions[node.id] || {x: 80 + index * 250, y: 160},
      data: {
        nodeType: node.type,
        label: node.label || spec.label || node.type,
        category: node.type.split("_")[0],
        config: node.config || {},
        sourceIdentity,
        spec,
      },
    };
  });
  const edges = workflow.definition.edges.map((edge, index) => ({
    id: edge.id || `edge-${index}`,
    source: edge.source_node,
    sourceHandle: edge.source_port,
    target: edge.target_node,
    targetHandle: edge.target_port,
    animated: true,
    ...edgeVisual(
      catalog.find(
        (item) => item.type === workflow.definition.nodes.find(
          (node) => node.id === edge.source_node,
        )?.type,
      )?.output_kind,
    ),
  }));
  return {nodes, edges};
}

function graphToPayload(name, description, nodes, edges) {
  return {
    name,
    description,
    definition: {
      schema_version: 1,
      nodes: nodes.map((node) => ({
        id: node.id,
        type: node.data.nodeType,
        label: node.data.label || null,
        config: node.data.config || {},
      })),
      edges: edges.map((edge) => ({
        id: edge.id,
        source_node: edge.source,
        source_port: edge.sourceHandle || "output",
        target_node: edge.target,
        target_port: edge.targetHandle || "input",
      })),
    },
    layout: Object.fromEntries(
      nodes.map((node) => [node.id, {x: Math.round(node.position.x), y: Math.round(node.position.y)}]),
    ),
  };
}

function App() {
  const [catalog, setCatalog] = useState([]);
  const [profiles, setProfiles] = useState([]);
  const [imports, setImports] = useState([]);
  const [analysisOptions, setAnalysisOptions] = useState([]);
  const [schemas, setSchemas] = useState([]);
  const [activeProject, setActiveProject] = useState(null);
  const [workflows, setWorkflows] = useState([]);
  const [workflowId, setWorkflowId] = useState("");
  const [workflowMeta, setWorkflowMeta] = useState({name: "", description: "", is_builtin: false});
  const [nodes, setNodes, onNodesChange] = useNodesState([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const [selectedNodeId, setSelectedNodeId] = useState(null);
  const [notice, setNotice] = useState({text: "Завантаження…", error: false});
  const [dirty, setDirty] = useState(false);
  const [advancedConfigText, setAdvancedConfigText] = useState("{}");
  const {screenToFlowPosition} = useReactFlow();

  const selectedNode = useMemo(
    () => nodes.find((node) => node.id === selectedNodeId) || null,
    [nodes, selectedNodeId],
  );
  const selectedNodes = useMemo(
    () => nodes.filter((node) => node.selected),
    [nodes],
  );

  useEffect(() => {
    setAdvancedConfigText(JSON.stringify(selectedNode?.data.config || {}, null, 2));
  }, [selectedNodeId, selectedNode?.data.config]);

  useEffect(() => {
    function selectAllNodes(event) {
      const target = event.target;
      const isEditorField = target instanceof HTMLElement && (
        ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
        || target.isContentEditable
      );
      if (
        workflowMeta.is_builtin
        || isEditorField
        || !(event.ctrlKey || event.metaKey)
        || event.key.toLowerCase() !== "a"
      ) return;
      event.preventDefault();
      setNodes((current) => current.map((node) => ({...node, selected: true})));
      setEdges((current) => current.map((edge) => ({...edge, selected: true})));
      setSelectedNodeId((current) => current || nodes[0]?.id || null);
    }
    window.addEventListener("keydown", selectAllNodes);
    return () => window.removeEventListener("keydown", selectAllNodes);
  }, [workflowMeta.is_builtin, nodes, setNodes, setEdges]);

  const refreshCatalog = useCallback(async (selectId = null) => {
    const [
      nodeTypesResult,
      profileResult,
      workflowResult,
      importResult,
      projectResult,
      analysisResult,
      schemaResult,
    ] = await Promise.all([
      api("/api/workflow-node-types"),
      api("/api/analysis-profiles"),
      api("/api/workflows"),
      api("/api/imports"),
      api("/api/projects"),
      api("/api/analysis-options"),
      api("/api/analysis-schemas"),
    ]);
    setCatalog(nodeTypesResult);
    setProfiles(profileResult);
    setWorkflows(workflowResult);
    setImports(importResult);
    setAnalysisOptions(analysisResult);
    setSchemas(schemaResult);
    setActiveProject(
      projectResult.items.find((item) => item.id === projectResult.active_project_id) || null,
    );
    const nextId = selectId || workflowId || workflowResult[0]?.id;
    if (nextId) {
      const workflow = workflowResult.find((item) => item.id === nextId) || workflowResult[0];
      loadWorkflow(workflow, nodeTypesResult, importResult);
    }
    setNotice({text: "Готово", error: false});
  }, [workflowId]);

  useEffect(() => {
    refreshCatalog().catch((error) => setNotice({text: error.message, error: true}));
  }, []);

  function loadWorkflow(workflow, nodeCatalog = catalog, sourceImports = imports) {
    if (!workflow) return;
    const graph = definitionToGraph(workflow, nodeCatalog, sourceImports);
    setWorkflowId(workflow.id);
    setWorkflowMeta({
      name: workflow.name,
      description: workflow.description,
      is_builtin: workflow.is_builtin,
    });
    setNodes(graph.nodes);
    setEdges(graph.edges);
    setSelectedNodeId(null);
    setDirty(false);
  }

  const isConnectionValid = useCallback((connection) => {
    const source = nodes.find((node) => node.id === connection.source);
    const target = nodes.find((node) => node.id === connection.target);
    if (!source || !target || source.id === target.id) return false;
    return source.data.spec.output_kind === target.data.spec.input_kind;
  }, [nodes]);

  const onConnect = useCallback((connection) => {
    if (!isConnectionValid(connection)) {
      setNotice({text: "Несумісні типи портів", error: true});
      return;
    }
    const source = nodes.find((node) => node.id === connection.source);
    setEdges((current) => addEdge({
      ...connection,
      id: `${connection.source}-${connection.target}-${Date.now()}`,
      animated: true,
      ...edgeVisual(source?.data.spec.output_kind),
    }, current));
    const target = nodes.find((node) => node.id === connection.target);
    if (target?.data.nodeType === "compare_findings") {
      const connected = [
        ...edges
          .filter((edge) => edge.target === connection.target)
          .map((edge) => edge.source),
        connection.source,
      ];
      const unique = [...new Set(connected)];
      setNodes((current) => current.map((node) => node.id === target.id
        ? {
            ...node,
            data: {
              ...node.data,
              config: {
                ...node.data.config,
                baseline_node_id: unique[0],
                current_node_id: unique[1],
              },
            },
          }
        : node));
    }
    setDirty(true);
  }, [isConnectionValid, nodes, edges, setEdges, setNodes]);

  function addNodeType(spec, position = null) {
    if (workflowMeta.is_builtin) {
      setNotice({text: "Спочатку створіть копію built-in workflow", error: true});
      return;
    }
    const base = spec.type.replaceAll("_", "-");
    let index = 1;
    let id = `${base}-${index}`;
    while (nodes.some((node) => node.id === id)) id = `${base}-${++index}`;
    const expectedRole = spec.type === "synthesis_profile"
      ? "synthesizer"
      : "extractor";
    const profile = profiles.find((item) => item.role === expectedRole);
    let config = ["analysis_profile", "synthesis_profile"].includes(spec.type) && profile
      ? {profile_id: profile.id}
      : {};
    if (spec.type === "previous_result_source") {
      const analysis = analysisOptions.find((item) => item.has_structured_result);
      config = analysis ? {analysis_id: analysis.id} : {};
    } else if (spec.type === "finding_collection_source") {
      config = {limit: 500};
    } else if (spec.type === "compare_findings") {
      config = {match_strategy: "title_and_type", confidence_delta: 0.05};
    }
    setNodes((current) => [...current, {
      id,
      type: "pipeline",
      position: position || {x: 160 + current.length * 35, y: 100 + current.length * 25},
      data: {
        nodeType: spec.type,
        label: spec.label,
        category: spec.type.split("_")[0],
        config,
        spec,
      },
    }]);
    setSelectedNodeId(id);
    setDirty(true);
  }

  function patchSelectedConfig(patch) {
    setNodes((current) => current.map((node) => node.id === selectedNodeId
      ? (() => {
          const config = {...node.data.config};
          Object.entries(patch).forEach(([key, value]) => {
            if (value === undefined || value === "") delete config[key];
            else config[key] = value;
          });
          return {...node, data: {...node.data, config}};
        })()
      : node));
    setDirty(true);
  }

  function patchContextOption(key, value) {
    if (!selectedNodeId) return;
    setNodes((current) => current.map((node) => {
      if (node.id !== selectedNodeId) return node;
      const config = {...node.data.config};
      const contextOptions = {...(config.context_options || {})};
      if (value === undefined) delete contextOptions[key];
      else contextOptions[key] = value;
      if (Object.keys(contextOptions).length) config.context_options = contextOptions;
      else delete config.context_options;
      return {...node, data: {...node.data, config}};
    }));
    setDirty(true);
  }

  function applyAdvancedConfig() {
    try {
      const parsed = JSON.parse(advancedConfigText);
      if (!parsed || Array.isArray(parsed) || typeof parsed !== "object") {
        throw new Error("Advanced params мають бути JSON-обʼєктом");
      }
      setNodes((current) => current.map((node) => node.id === selectedNodeId
        ? {...node, data: {...node.data, config: parsed}}
        : node));
      setDirty(true);
      setNotice({text: "Advanced params застосовано; перевірте DAG", error: false});
    } catch (error) {
      setNotice({text: error.message, error: true});
    }
  }

  function onPaletteDragStart(event, spec) {
    event.dataTransfer.setData("application/tg-workflow-node", spec.type);
    event.dataTransfer.effectAllowed = "move";
  }

  function onCanvasDrop(event) {
    event.preventDefault();
    const nodeType = event.dataTransfer.getData("application/tg-workflow-node");
    const spec = catalog.find((item) => item.type === nodeType);
    if (!spec) return;
    addNodeType(spec, screenToFlowPosition({x: event.clientX, y: event.clientY}));
  }

  function patchSelectedLabel(label) {
    setNodes((current) => current.map((node) => node.id === selectedNodeId
      ? {...node, data: {...node.data, label}}
      : node));
    setDirty(true);
  }

  function selectSourceImport(importId) {
    const sourceIdentity = imports.find((item) => item.id === importId) || null;
    setNodes((current) => current.map((node) => node.id === selectedNodeId
      ? {
          ...node,
          data: {
            ...node.data,
            sourceIdentity,
            config: {...node.data.config, import_id: importId || undefined},
          },
        }
      : node));
    setDirty(true);
  }

  async function refreshSourceIdentity() {
    const importId = selectedNode?.data.config.import_id;
    if (!importId) return;
    try {
      const updated = await api(`/api/imports/${importId}/refresh-identity`, {method: "POST"});
      const nextImports = imports.map((item) => item.id === updated.id ? updated : item);
      setImports(nextImports);
      setNodes((current) => current.map((node) => (
        node.data.nodeType === "telegram_source" && node.data.config.import_id === updated.id
          ? {...node, data: {...node.data, sourceIdentity: updated}}
          : node
      )));
      setNotice({text: `Оновлено Telegram identity: ${updated.chat_title}`, error: false});
    } catch (error) {
      setNotice({text: error.message, error: true});
    }
  }

  function deleteSelected() {
    if (workflowMeta.is_builtin) return;
    const selectedIds = new Set(selectedNodes.map((node) => node.id));
    if (!selectedIds.size && selectedNode) selectedIds.add(selectedNode.id);
    if (!selectedIds.size) return;
    setNodes((current) => current.filter((node) => !selectedIds.has(node.id)));
    setEdges((current) => current.filter(
      (edge) => !selectedIds.has(edge.source) && !selectedIds.has(edge.target),
    ));
    setSelectedNodeId(null);
    setDirty(true);
  }

  async function validateCurrent() {
    try {
      const payload = graphToPayload(workflowMeta.name, workflowMeta.description, nodes, edges);
      const result = await api("/api/workflows/validate", {
        method: "POST",
        body: JSON.stringify(payload.definition),
      });
      setNotice({text: `DAG валідний: ${result.execution_order.join(" → ")}`, error: false});
      return true;
    } catch (error) {
      setNotice({text: error.message, error: true});
      return false;
    }
  }

  async function saveWorkflow() {
    if (workflowMeta.is_builtin) {
      setNotice({text: "Built-in workflow read-only; натисніть «Створити копію»", error: true});
      return;
    }
    if (!(await validateCurrent())) return;
    try {
      const payload = graphToPayload(workflowMeta.name, workflowMeta.description, nodes, edges);
      const saved = await api(workflowId ? `/api/workflows/${workflowId}` : "/api/workflows", {
        method: workflowId ? "PUT" : "POST",
        body: JSON.stringify(payload),
      });
      await refreshCatalog(saved.id);
      setNotice({text: `Збережено ${saved.name} · v${saved.version}`, error: false});
    } catch (error) {
      setNotice({text: error.message, error: true});
    }
  }

  async function duplicateWorkflow() {
    if (!workflowId) return;
    const name = window.prompt("Назва копії", `${workflowMeta.name} — копія`);
    if (!name) return;
    try {
      const saved = await api(`/api/workflows/${workflowId}/duplicate?name=${encodeURIComponent(name)}`, {method: "POST"});
      await refreshCatalog(saved.id);
      setNotice({text: "Створено редаговану копію", error: false});
    } catch (error) {
      setNotice({text: error.message, error: true});
    }
  }

  function newWorkflow() {
    setWorkflowId("");
    setWorkflowMeta({name: "Новий workflow", description: "", is_builtin: false});
    setNodes([]);
    setEdges([]);
    setSelectedNodeId(null);
    setDirty(true);
    setNotice({text: "Додайте Source, Analysis Profile, Verifier і Report", error: false});
  }

  return (
    <div className="editor-shell">
      <header className="editor-header">
        <div>
          <a href="/">← TG AI Analyst</a>
          <h1>Visual Intelligence Pipeline Builder</h1>
          {activeProject && <p className="editor-project">Проєкт: <strong>{activeProject.name}</strong></p>}
        </div>
        <div className="header-actions">
          <button onClick={newWorkflow}>Новий</button>
          <button onClick={duplicateWorkflow}>Створити копію</button>
          <button onClick={validateCurrent}>Перевірити DAG</button>
          <button className="primary" onClick={saveWorkflow}>Зберегти{dirty ? " *" : ""}</button>
        </div>
      </header>

      <aside className="workflow-sidebar">
        <label>Workflow
          <select value={workflowId} onChange={(event) => loadWorkflow(workflows.find((item) => item.id === event.target.value))}>
            {workflows.map((workflow) => (
              <option key={workflow.id} value={workflow.id}>
                {workflow.is_builtin ? "◆ " : ""}{workflow.name}
              </option>
            ))}
          </select>
        </label>
        <label>Назва
          <input
            value={workflowMeta.name}
            disabled={workflowMeta.is_builtin}
            onChange={(event) => {
              setWorkflowMeta((current) => ({...current, name: event.target.value}));
              setDirty(true);
            }}
          />
        </label>
        <label>Опис
          <textarea
            rows="3"
            value={workflowMeta.description}
            disabled={workflowMeta.is_builtin}
            onChange={(event) => {
              setWorkflowMeta((current) => ({...current, description: event.target.value}));
              setDirty(true);
            }}
          />
        </label>
        {workflowMeta.is_builtin && <p className="readonly-note">Built-in workflow read-only. Створіть копію для редагування.</p>}
        <h2>Node palette</h2>
        <div className="node-palette">
          {catalog.map((spec) => (
            <button
              key={spec.type}
              draggable={!workflowMeta.is_builtin}
              onDragStart={(event) => onPaletteDragStart(event, spec)}
              onClick={() => addNodeType(spec)}
              title={`${spec.description || spec.label}\n${spec.use_when || ""}`}
            >
              <span style={{background: COLORS[spec.output_kind] || "#8493a1"}} />
              <strong>{spec.label}</strong>
              <small>{spec.output_kind}</small>
            </button>
          ))}
        </div>
      </aside>

      <main
        className="canvas-wrap"
        onDrop={onCanvasDrop}
        onDragOver={(event) => {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }}
      >
        <ReactFlow
          nodes={nodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={(changes) => {
            onNodesChange(changes);
            if (changes.some((change) => change.type === "position" && change.dragging === false)) setDirty(true);
          }}
          onEdgesChange={(changes) => {
            onEdgesChange(changes);
            if (changes.some((change) => change.type === "remove")) setDirty(true);
          }}
          onConnect={onConnect}
          isValidConnection={isConnectionValid}
          onNodeClick={(_event, node) => setSelectedNodeId(node.id)}
          onNodesDelete={(deleted) => {
            if (deleted.some((node) => node.id === selectedNodeId)) setSelectedNodeId(null);
            if (deleted.length) setDirty(true);
          }}
          onEdgesDelete={(deleted) => {
            if (deleted.length) setDirty(true);
          }}
          selectionKeyCode={["Shift", "Control"]}
          multiSelectionKeyCode={["Control", "Shift"]}
          fitView
          deleteKeyCode={workflowMeta.is_builtin ? null : ["Delete", "Backspace"]}
        >
          <Background color="#26333d" gap={24} />
          <Controls />
          <MiniMap nodeColor={(node) => COLORS[node.data?.spec?.output_kind] || "#8493a1"} />
        </ReactFlow>
      </main>

      <aside className="inspector">
        <h2>Node inspector</h2>
        {selectedNodes.length > 1 && (
          <p className="selection-summary">
            Вибрано нод: <strong>{selectedNodes.length}</strong>. Del видалить усі.
          </p>
        )}
        {!selectedNode && <p className="muted">Оберіть ноду на canvas.</p>}
        {selectedNode && (
          <>
            <label>Назва ноди
              <input
                value={selectedNode.data.label || ""}
                disabled={workflowMeta.is_builtin}
                maxLength="120"
                onChange={(event) => patchSelectedLabel(event.target.value)}
              />
            </label>
            <label>ID<input value={selectedNode.id} disabled /></label>
            <label>Тип<input value={selectedNode.data.nodeType} disabled /></label>
            <div className="type-contract">
              <span>{selectedNode.data.spec.input_kind || "—"}</span>
              <b>→</b>
              <span>{selectedNode.data.spec.output_kind}</span>
            </div>
            <details className="node-guide" open>
              <summary>Короткий гайд</summary>
              <p><strong>Що робить:</strong> {selectedNode.data.spec.description || "Обробляє дані workflow."}</p>
              <p><strong>Коли використовувати:</strong> {selectedNode.data.spec.use_when || "Коли цей тип відповідає потрібному етапу pipeline."}</p>
              <p><strong>Як налаштувати:</strong> {selectedNode.data.spec.how_to || "Заповніть параметри нижче та перевірте DAG."}</p>
            </details>
            {selectedNode.data.nodeType === "telegram_source" && (
              <div className="source-inspector">
                <label>Telegram import
                  <select
                    value={selectedNode.data.config.import_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => selectSourceImport(event.target.value)}
                  >
                    <option value="">Імпорт із форми запуску</option>
                    {imports.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.chat_title} ({item.imported_count})
                      </option>
                    ))}
                  </select>
                </label>
                {selectedNode.data.sourceIdentity && (
                  <div className="source-preview">
                    {selectedNode.data.sourceIdentity.avatar_data_url
                      ? <img src={selectedNode.data.sourceIdentity.avatar_data_url} alt="" />
                      : <span>{selectedNode.data.sourceIdentity.chat_title.slice(0, 1)}</span>}
                    <div>
                      <strong>{selectedNode.data.sourceIdentity.chat_title}</strong>
                      <small>{selectedNode.data.sourceIdentity.chat_username
                        ? `@${selectedNode.data.sourceIdentity.chat_username}`
                        : String(selectedNode.data.sourceIdentity.chat_id)}</small>
                    </div>
                    <button type="button" onClick={refreshSourceIdentity}>↻</button>
                  </div>
                )}
                <LimitEditor
                  label="Кількість повідомлень"
                  flag={selectedNode.data.config.limit_messages}
                  value={selectedNode.data.config.message_count}
                  valueLabel="Максимум повідомлень"
                  min="1"
                  max="10000"
                  fallback={500}
                  disabled={workflowMeta.is_builtin}
                  onChange={({flag, value}) => patchSelectedConfig({
                    limit_messages: flag,
                    message_count: value,
                  })}
                />
                <LimitEditor
                  label="Розмір текстового корпусу"
                  flag={selectedNode.data.config.limit_chars}
                  value={selectedNode.data.config.max_input_chars}
                  valueLabel="Максимум символів"
                  min="1000"
                  max="5000000"
                  fallback={120000}
                  disabled={workflowMeta.is_builtin}
                  onChange={({flag, value}) => patchSelectedConfig({
                    limit_chars: flag,
                    max_input_chars: value,
                  })}
                />
              </div>
            )}
            {selectedNode.data.nodeType === "previous_result_source" && (
              <div className="config-section">
                <label>Попередній structured result
                  <select
                    value={selectedNode.data.config.analysis_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({analysis_id: event.target.value})}
                  >
                    <option value="">Оберіть аналіз</option>
                    {analysisOptions
                      .filter((item) => item.has_structured_result)
                      .map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.import_title} · {new Date(item.created_at).toLocaleString("uk-UA")} · {item.model}
                        </option>
                      ))}
                  </select>
                </label>
                <small className="muted">Нода відтворює typed findings без нового LLM-запиту.</small>
              </div>
            )}
            {selectedNode.data.nodeType === "finding_collection_source" && (
              <div className="config-section">
                <label>Імпорт
                  <select
                    value={selectedNode.data.config.import_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({import_id: event.target.value || undefined})}
                  >
                    <option value="">Усі імпорти проєкту</option>
                    {imports.map((item) => (
                      <option key={item.id} value={item.id}>{item.chat_title}</option>
                    ))}
                  </select>
                </label>
                <label>Конкретний аналіз
                  <select
                    value={selectedNode.data.config.analysis_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({analysis_id: event.target.value || undefined})}
                  >
                    <option value="">Усі аналізи</option>
                    {analysisOptions
                      .filter((item) => item.has_structured_result)
                      .map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.import_title} · {new Date(item.created_at).toLocaleString("uk-UA")}
                        </option>
                      ))}
                  </select>
                </label>
                <label>Schema
                  <select
                    value={selectedNode.data.config.schema_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({schema_id: event.target.value || undefined})}
                  >
                    <option value="">Усі схеми</option>
                    {schemas.map((schema) => (
                      <option key={schema.schema_id} value={schema.schema_id}>{schema.schema_id} · {schema.title}</option>
                    ))}
                  </select>
                </label>
                <label>Тип finding
                  <input
                    value={selectedNode.data.config.finding_type || ""}
                    placeholder="Усі типи"
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({finding_type: event.target.value || undefined})}
                  />
                </label>
                <label>Пошук
                  <input
                    value={selectedNode.data.config.search || ""}
                    placeholder="Назва, текст, entity або tag"
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({search: event.target.value || undefined})}
                  />
                </label>
                <OptionalNumber
                  label="Мінімальний confidence"
                  value={selectedNode.data.config.min_confidence}
                  min="0"
                  max="1"
                  step="0.01"
                  placeholder="Без порога"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({min_confidence: value})}
                />
                <OptionalNumber
                  label="Максимум findings"
                  value={selectedNode.data.config.limit}
                  min="1"
                  max="5000"
                  placeholder="500"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({limit: value || 500})}
                />
              </div>
            )}
            {["analysis_profile", "synthesis_profile"].includes(selectedNode.data.nodeType) && (
              <div className="config-section">
                <label>Analysis profile
                  <select
                    value={selectedNode.data.config.profile_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({profile_id: event.target.value})}
                  >
                    {profiles
                      .filter((profile) => profile.role === (
                        selectedNode.data.nodeType === "synthesis_profile"
                          ? "synthesizer"
                          : "extractor"
                      ))
                      .map((profile) => (
                        <option key={profile.id} value={profile.id}>{profile.name}</option>
                      ))}
                  </select>
                </label>
                <details className="parameter-group" open>
                  <summary>Generation overrides</summary>
                  <label>Модель
                    <input
                      value={selectedNode.data.config.model || ""}
                      placeholder="Із профілю"
                      disabled={workflowMeta.is_builtin}
                      onChange={(event) => patchSelectedConfig({model: event.target.value || undefined})}
                    />
                  </label>
                  <OptionalNumber
                    label="Temperature"
                    value={selectedNode.data.config.temperature}
                    min="0"
                    max="2"
                    step="0.01"
                    disabled={workflowMeta.is_builtin}
                    onChange={(value) => patchSelectedConfig({temperature: value})}
                  />
                  <OptionalNumber
                    label="Max output tokens"
                    value={selectedNode.data.config.max_tokens}
                    min="64"
                    max="1000000"
                    disabled={workflowMeta.is_builtin}
                    onChange={(value) => patchSelectedConfig({max_tokens: value})}
                  />
                </details>
                {selectedNode.data.nodeType === "analysis_profile" && (
                  <>
                    <LimitEditor
                      label="Додатковий ліміт повідомлень"
                      flag={selectedNode.data.config.limit_messages}
                      value={selectedNode.data.config.message_count}
                      valueLabel="Максимум повідомлень для цієї ноди"
                      min="1"
                      max="10000"
                      fallback={500}
                      disabled={workflowMeta.is_builtin}
                      onChange={({flag, value}) => patchSelectedConfig({
                        limit_messages: flag,
                        message_count: value,
                      })}
                    />
                    <details className="parameter-group">
                      <summary>Поля вхідних повідомлень</summary>
                      <p className="muted">
                        Перевизначає профіль лише для цієї ноди. Source ref зберігається завжди,
                        щоб findings можна було перевірити.
                      </p>
                      {[
                        ["include_text", "Текст"],
                        ["include_sender", "Автор"],
                        ["include_date", "Дата й час"],
                        ["include_message_id", "ID повідомлення"],
                        ["include_engagement", "Перегляди й пересилання"],
                        ["include_reply_context", "Reply-посилання"],
                        ["include_media_type", "Тип медіа"],
                      ].map(([key, label]) => (
                        <ContextOptionEditor
                          key={key}
                          label={label}
                          value={selectedNode.data.config.context_options?.[key]}
                          disabled={workflowMeta.is_builtin}
                          onChange={(value) => patchContextOption(key, value)}
                        />
                      ))}
                    </details>
                  </>
                )}
                <LimitEditor
                  label={selectedNode.data.nodeType === "synthesis_profile"
                    ? "Розмір candidate context"
                    : "Розмір prompt corpus"}
                  flag={selectedNode.data.config.limit_chars}
                  value={selectedNode.data.config.max_input_chars}
                  valueLabel="Максимум символів"
                  min="2000"
                  max="5000000"
                  fallback={120000}
                  disabled={workflowMeta.is_builtin}
                  onChange={({flag, value}) => patchSelectedConfig({
                    limit_chars: flag,
                    max_input_chars: value,
                  })}
                />
                {selectedNode.data.nodeType === "synthesis_profile" && (
                  <OptionalNumber
                    label="Максимум candidates"
                    value={selectedNode.data.config.max_candidates}
                    min="1"
                    max="100000"
                    placeholder="Усі"
                    disabled={workflowMeta.is_builtin}
                    onChange={(value) => patchSelectedConfig({max_candidates: value})}
                  />
                )}
              </div>
            )}
            {selectedNode.data.nodeType === "message_filter" && (
              <div className="config-section">
                <label>Keywords
                  <input
                    value={(selectedNode.data.config.keywords || []).join(", ")}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({
                      keywords: event.target.value.split(",").map((item) => item.trim()).filter(Boolean),
                    })}
                  />
                </label>
                <label>Логіка keywords
                  <select
                    value={selectedNode.data.config.keyword_mode || "any"}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({keyword_mode: event.target.value})}
                  >
                    <option value="any">Будь-яке слово</option>
                    <option value="all">Усі слова</option>
                  </select>
                </label>
                <label>Min length
                  <input
                    type="number"
                    min="0"
                    value={selectedNode.data.config.min_length || 0}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({min_length: Number(event.target.value)})}
                  />
                </label>
                <label>Sender IDs
                  <input
                    value={(selectedNode.data.config.sender_ids || []).join(", ")}
                    placeholder="123, 456"
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({
                      sender_ids: event.target.value.split(",")
                        .map((item) => item.trim())
                        .filter(Boolean)
                        .map(Number)
                        .filter(Number.isFinite),
                    })}
                  />
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedNode.data.config.require_media)}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({require_media: event.target.checked})}
                  />
                  Лише повідомлення з медіа
                </label>
                <OptionalNumber
                  label="Мінімум переглядів"
                  value={selectedNode.data.config.min_views}
                  min="0"
                  placeholder="Не фільтрувати"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({min_views: value})}
                />
                <OptionalNumber
                  label="Максимум результатів"
                  value={selectedNode.data.config.max_items}
                  min="1"
                  max="100000"
                  placeholder="Усі"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({max_items: value})}
                />
              </div>
            )}
            {selectedNode.data.nodeType === "compare_findings" && (
              <div className="config-section">
                <label>Baseline node
                  <select
                    value={selectedNode.data.config.baseline_node_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({baseline_node_id: event.target.value || undefined})}
                  >
                    <option value="">Перший підключений input</option>
                    {nodes
                      .filter((node) => node.id !== selectedNode.id && node.data.spec.output_kind === "analysis_collection")
                      .map((node) => <option key={node.id} value={node.id}>{node.data.label} · {node.id}</option>)}
                  </select>
                </label>
                <label>Current node
                  <select
                    value={selectedNode.data.config.current_node_id || ""}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({current_node_id: event.target.value || undefined})}
                  >
                    <option value="">Другий підключений input</option>
                    {nodes
                      .filter((node) => node.id !== selectedNode.id && node.data.spec.output_kind === "analysis_collection")
                      .map((node) => <option key={node.id} value={node.id}>{node.data.label} · {node.id}</option>)}
                  </select>
                </label>
                <label>Стратегія зіставлення
                  <select
                    value={selectedNode.data.config.match_strategy || "title_and_type"}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({match_strategy: event.target.value})}
                  >
                    <option value="title_and_type">Schema + type + title</option>
                    <option value="title">Schema + title</option>
                  </select>
                </label>
                <OptionalNumber
                  label="Значуща зміна confidence"
                  value={selectedNode.data.config.confidence_delta}
                  min="0"
                  max="1"
                  step="0.01"
                  placeholder="0.05"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({confidence_delta: value ?? 0.05})}
                />
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedNode.data.config.include_unchanged)}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({include_unchanged: event.target.checked})}
                  />
                  Включати findings без змін
                </label>
              </div>
            )}
            {selectedNode.data.nodeType === "merge_findings" && (
              <div className="config-section">
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedNode.data.config.deduplicate)}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({deduplicate: event.target.checked})}
                  />
                  Дедуплікувати однакові artifacts
                </label>
                <OptionalNumber
                  label="Максимум merged items"
                  value={selectedNode.data.config.max_items}
                  min="1"
                  max="100000"
                  placeholder="Усі"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({max_items: value})}
                />
              </div>
            )}
            {selectedNode.data.nodeType === "verify_evidence" && (
              <div className="config-section">
                <OptionalNumber
                  label="Мінімальний confidence"
                  value={selectedNode.data.config.min_confidence}
                  min="0"
                  max="1"
                  step="0.01"
                  placeholder="0"
                  disabled={workflowMeta.is_builtin}
                  onChange={(value) => patchSelectedConfig({min_confidence: value})}
                />
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedNode.data.config.require_sources)}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({require_sources: event.target.checked})}
                  />
                  Відкидати findings без валідних джерел
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={selectedNode.data.config.drop_invalid_refs !== false}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({drop_invalid_refs: event.target.checked})}
                  />
                  Видаляти невалідні source refs
                </label>
              </div>
            )}
            {selectedNode.data.nodeType === "render_report" && (
              <div className="config-section">
                <label>Заголовок звіту
                  <input
                    value={selectedNode.data.config.title || ""}
                    placeholder="Автоматичний"
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({title: event.target.value || undefined})}
                  />
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={selectedNode.data.config.include_branch_headings !== false}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({include_branch_headings: event.target.checked})}
                  />
                  Заголовки гілок
                </label>
                <label className="inline-check">
                  <input
                    type="checkbox"
                    checked={Boolean(selectedNode.data.config.include_evidence_summary)}
                    disabled={workflowMeta.is_builtin}
                    onChange={(event) => patchSelectedConfig({include_evidence_summary: event.target.checked})}
                  />
                  Evidence summary наприкінці
                </label>
              </div>
            )}
            <details className="advanced-params">
              <summary>Advanced params · JSON</summary>
              <textarea
                rows="12"
                value={advancedConfigText}
                disabled={workflowMeta.is_builtin}
                spellCheck="false"
                onChange={(event) => setAdvancedConfigText(event.target.value)}
              />
              <button type="button" disabled={workflowMeta.is_builtin} onClick={applyAdvancedConfig}>
                Застосувати JSON
              </button>
              <small>Допустимі поля визначає typed schema цієї ноди.</small>
            </details>
            <button className="danger" disabled={workflowMeta.is_builtin} onClick={deleteSelected}>
              {selectedNodes.length > 1
                ? `Видалити вибрані ноди (${selectedNodes.length})`
                : "Видалити ноду"}
            </button>
          </>
        )}
      </aside>

      <footer className={notice.error ? "error" : ""}>{notice.text}</footer>
    </div>
  );
}

createRoot(document.getElementById("root")).render(
  <React.StrictMode>
    <ReactFlowProvider>
      <App />
    </ReactFlowProvider>
  </React.StrictMode>,
);
