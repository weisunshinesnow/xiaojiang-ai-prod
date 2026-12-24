// 文章《MCP 进内网：闸门怎么补》配套示例：MCP 网关策略过滤器
// 这是可读的示例实现，不是可直接编译运行的成品：
//   1) 省略了 import、异常处理、指标埋点；
//   2) McpPolicyRegistry / AuditSink / IdentityResolver / OwnershipChecker 需要按自家平台实现；
//   3) 头部与 body 的一致校验此处只示意位置，真实实现要读 body 做比对（见 checkConsistency）。
// 设计要点见 005/006 两篇文章：策略查不到就拒绝；先写审计再放行；网关不解析 body 做路由。

package com.example.mcp.gateway;

import org.springframework.cloud.gateway.filter.GatewayFilterChain;
import org.springframework.cloud.gateway.filter.GlobalFilter;
import org.springframework.core.Ordered;
import org.springframework.web.server.ServerWebExchange;
import reactor.core.publisher.Mono;

public class McpPolicyFilter implements GlobalFilter, Ordered {

    private final McpPolicyRegistry registry;   // 策略表：启动加载 + 热更新
    private final AuditSink audit;              // 审计出口：JSONL / SIEM
    private final IdentityResolver identity;    // 用户身份只从登录态来

    public McpPolicyFilter(McpPolicyRegistry registry, AuditSink audit, IdentityResolver identity) {
        this.registry = registry;
        this.audit = audit;
        this.identity = identity;
    }

    @Override
    public Mono<Void> filter(ServerWebExchange exchange, GatewayFilterChain chain) {
        String method = exchange.getRequest().getHeaders().getFirst("Mcp-Method");
        String name = exchange.getRequest().getHeaders().getFirst("Mcp-Name");
        String proto = exchange.getRequest().getHeaders().getFirst("MCP-Protocol-Version");
        String origin = exchange.getRequest().getHeaders().getFirst("Origin");

        // 1) 来源头校验：非法即 403（防域名重绑定）
        if (!originAllowed(origin)) {
            return reject(exchange, "ORIGIN_INVALID");
        }

        // 2) 身份：只从登录态/上游已验证身份取，绝不读请求参数
        Caller caller = identity.fromSession(exchange);
        if (caller == null) {
            return reject(exchange, "ROLE_NOT_ALLOWED");
        }

        String server = routeToServer(exchange);          // /mcp/{server}

        // 3) 策略：查不到就拒绝，不给默认放行
        McpPolicy policy = registry.find(server, name);
        Decision decision = (policy == null)
                ? Decision.deny("TOOL_NOT_ALLOWED", null)
                : policy.evaluate(caller, method, proto);

        // 4) 先记账再放行：审计写失败就不放行
        try {
            audit.write(caller, server, name, method, decision, exchange);
        } catch (RuntimeException ex) {
            return reject(exchange, "AUDIT_UNAVAILABLE");
        }

        if (!decision.allow()) {
            return reject(exchange, decision.reason());
        }

        // 5) 头部与请求体一致校验（真实实现需读 body 比对工具名）
        if (!checkConsistency(exchange, name)) {
            return reject(exchange, "PROTOCOL_MISMATCH");
        }

        // 6) traceId 与身份注入下游，业务日志与审计用同一个 id
        return chain.filter(TraceContext.bind(exchange, caller, decision));
    }

    private boolean originAllowed(String origin) {
        if (origin == null) {
            return true;   // 非浏览器客户端可无 Origin；有则必须合法
        }
        return registry.allowedOrigins().contains(origin);
    }

    private Mono<Void> reject(ServerWebExchange exchange, String code) {
        // 返回 403/400/428/503 + JSON-RPC error，body 里带 request id 便于对账
        return ResponseWriter.jsonRpcError(exchange, code);
    }

    private boolean checkConsistency(ServerWebExchange exchange, String headerName) {
        // 见 McpConsistencyChecker：解析 body 的 method/params.name 与头部逐项比对
        return true;
    }

    private String routeToServer(ServerWebExchange exchange) {
        String path = exchange.getRequest().getURI().getPath();   // /mcp/erp-mcp
        return path.substring(path.lastIndexOf('/') + 1);
    }

    @Override
    public int getOrder() {
        return -100;   // 早于路由过滤器，先过策略
    }
}
