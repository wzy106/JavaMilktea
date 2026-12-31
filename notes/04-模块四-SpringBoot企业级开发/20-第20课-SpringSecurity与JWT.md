# 第 20 课：Spring Security 与 JWT

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 19 课：RabbitMQ 消息队列](19-第19课-RabbitMQ消息队列.md) · ➡️ 下一课：[第 21 课：AOP 切面编程](21-第21课-AOP切面编程.md)

> 🎬 **项目进度**：现在下单接口的 `memberId` 还是写死的 `1L` —— 谁都能冒充别人查订单、取消订单；管理员的"新增饮品/改库存"接口也毫无保护。这一课给奶茶星球加上正规的**注册 / 登录 / 鉴权**：使用 Spring Security + JWT，前端登录拿 Token，后续请求在 Header 带上 Token，后端验证签名并识别**当前是谁、什么角色**。
>
> 🎯 **本课目标**：理解认证 vs 授权、Session vs JWT；掌握 JWT 结构、签发与验签；用 BCrypt 安全存储密码；掌握 Spring Security 6 过滤器链与配置；实现 JWT 过滤器、登录注册接口、角色权限控制；识别 Token 泄露、越权（IDOR）等安全风险。

## 1. 认证（Authentication）vs 授权（Authorization）

| 概念 | 回答的问题 | 例子 |
| :--- | :--- | :--- |
| **认证 Authentication** | **你是谁？** | 手机号 + 密码登录，证明你是会员小甜 |
| **授权 Authorization** | **你能干什么？** | 普通会员能下单；管理员才能新增饮品、改库存；会员只能看自己的订单 |

一句话：**认证是进门查身份证，授权是进门后看你能进哪个房间。**

## 2. Session 认证 vs JWT 认证

**传统 Session-Cookie 方案**：

```text
登录成功 -> 服务器把用户信息存进 Session（内存/Redis），响应 Set-Cookie: JSESSIONID=xxx
后续请求 -> 浏览器自动带 Cookie: JSESSIONID=xxx -> 服务器根据 ID 找到 Session -> 知道是谁
```

- 问题：**服务端有状态**。多台服务器需要 Session 共享（粘性会话 / 复制 / Spring Session Redis）；移动端/跨域/第三方调用 Cookie 不方便。

**JWT（JSON Web Token）方案（无状态令牌）**：

```text
登录成功 -> 服务器用密钥签发一个 JWT（里面有会员 id、角色、过期时间），返回给前端
前端保存 Token（localStorage / 内存 / httpOnly Cookie）
后续请求 -> Header: Authorization: Bearer <token>
服务器只验证签名和过期时间就能知道你是谁 —— 不需要在服务器保存会话
```

- 优势：**无状态**、易横向扩展（服务端不存 Session）、跨语言跨端通用、自包含（携带基本身份信息）；
- 劣势：**一旦签发，到期前无法自然失效**（要提前作废需黑名单/白名单）；Token 比 Session ID 长；每次请求都传输。

## 3. JWT 结构与原理

**JWT 长这样**：`Header.Payload.Signature` 三段，用 `.` 分隔，每段用 **Base64URL** 编码（`+`→`-`、`/`→`_`、去掉 `=`）：

```text
eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9 . eyJzdWIiOiIxIiwicm9sZSI6Ik1FTUJFUiIsImV4cCI6MTcwMDAwMDAwMH0 . 4fGk2...signature...
└──────────── Header ─────────────┘   └──────────────────── Payload ─────────────────────┘   └────── Signature ───────┘
```

**① Header（头部）**——声明类型和签名算法：

```json
{ "alg": "HS256", "typ": "JWT" }
```

**② Payload（载荷）**——标准声明 + 自定义声明：

```json
{
  "sub": "1001",          // subject：用户 ID（标准字段）
  "role": "MEMBER",       // 自定义：角色
  "iat": 1700000000,      // issuedAt：签发时间（秒）
  "exp": 1700007200,      // expiration：过期时间
  "jti": "uuid-xxx"       // JWT ID：唯一标识，可用于黑名单注销
}
```

**③ Signature（签名）**——防篡改：

```text
HMACSHA256( base64UrlEncode(header) + "." + base64UrlEncode(payload), secretKey )
```

**关键安全结论（面试常考）**：

- **Payload 只是 Base64URL 编码，不是加密！** 任何人都能解码看到里面内容（打开 jwt.io 就能看）。所以**绝不能在 Payload 放密码、身份证、手机号等敏感信息**。
- 黑客改了 Payload（比如把 role 改成 ADMIN），但不知道密钥，算不出正确签名 → 服务器验签失败拒绝；**签名保证的是完整性和来源**。
- **Token 被盗 = 身份被盗**：攻击者拿到有效 Token 可以直接冒充，所以必须 **HTTPS 传输** + **较短有效期**（如 2 小时）+ 敏感操作二次校验。
- **登出/封号如何让 Token 立即失效？** 方案：Redis 黑名单 `jwt:blacklist:{jti}`，TTL 设置为 Token 剩余有效期，过滤器验签后检查黑名单；或用短有效期 Access Token + 长有效期 Refresh Token（刷新时可拒绝）。
- **密钥必须保密且足够强**（HS256 ≥ 256 bit 即 ≥ 32 字节随机串），放环境变量/配置中心，不要写进 Git；泄露后所有人都能伪造 Token，只能换密钥让全部旧 Token 失效。
- **不要信任 Token Header 里的 alg**：`alg=none` 攻击通过把算法改成 none 绕过验签 —— 使用成熟的 jjwt 解析器并指定验签密钥会强制校验算法，不要自己手写 JWT 解析。

## 4. 引入依赖与 yml 配置

```xml
<dependency>
    <groupId>org.springframework.boot</groupId>
    <artifactId>spring-boot-starter-security</artifactId>
</dependency>

<!-- JJWT 0.12.x：API 与实现分开引入（api 编译时，impl/jackson 运行期） -->
<dependency>
    <groupId>io.jsonwebtoken</groupId>
    <artifactId>jjwt-api</artifactId>
    <version>0.12.5</version>
</dependency>
<dependency>
    <groupId>io.jsonwebtoken</groupId>
    <artifactId>jjwt-impl</artifactId>
    <version>0.12.5</version>
    <scope>runtime</scope>
</dependency>
<dependency>
    <groupId>io.jsonwebtoken</groupId>
    <artifactId>jjwt-jackson</artifactId>
    <version>0.12.5</version>
    <scope>runtime</scope>
</dependency>
```

```yaml
jwt:
  # 生成建议：openssl rand -base64 48；这里仅为示例，生产必须用环境变量 JWT_SECRET 注入
  secret: ${JWT_SECRET:milktea-planet-demo-secret-key-change-me-in-production-2024!}
  expire-minutes: 120
```

> **jjwt 版本 API 注意**：老教程（0.11.x）写法是 `Jwts.builder().setSubject(...).setSigningKey(SECRET).compact()` 和 `Jwts.parser().setSigningKey(...).parseClaimsJws(token)`；**0.12.x** 改为 `.subject/.claim/.issuedAt/.expiration/.signWith(key)` 与 `Jwts.parser().verifyWith(key).build().parseSignedClaims(token)`。混用新旧 API 会编译报错。下面统一用 0.12.x 写法。

## 5. 工具类：`JwtUtils` 与密码编码器

```java
package com.milktea.planet.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.JwtException;
import io.jsonwebtoken.Jwts;
import io.jsonwebtoken.security.Keys;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import javax.crypto.SecretKey;
import java.nio.charset.StandardCharsets;
import java.util.Date;
import java.util.UUID;

@Component
public class JwtUtils {

    private final SecretKey key;
    private final long expireMillis;

    public JwtUtils(@Value("${jwt.secret}") String secret,
                    @Value("${jwt.expire-minutes:120}") long expireMinutes) {
        byte[] keyBytes = secret.getBytes(StandardCharsets.UTF_8);
        if (keyBytes.length < 32) {
            throw new IllegalArgumentException("jwt.secret 长度至少需要 32 字节（256 bit）");
        }
        this.key = Keys.hmacShaKeyFor(keyBytes);   // 生成 HMAC SecretKey（长度决定可用算法：32B→HS256、48B→HS384、64B→HS512）
        this.expireMillis = expireMinutes * 60_000L;
    }

    /** 签发 Token：把用户 ID、角色、唯一 ID 放入载荷 */
    public String generateToken(Long memberId, String role) {
        Date now = new Date();
        return Jwts.builder()
                .subject(String.valueOf(memberId))        // sub = memberId
                .claim("role", role)                      // 自定义角色
                .issuedAt(now)                            // iat
                .expiration(new Date(now.getTime() + expireMillis))  // exp
                .id(UUID.randomUUID().toString())         // jti，可用于黑名单
                .signWith(key)                            // 按密钥长度自动选择 HS256/384/512 中最强的
                .compact();
    }

    /**
     * 解析并验签 Token。
     * @throws io.jsonwebtoken.ExpiredJwtException Token 过期
     * @throws JwtException 签名错误 / 格式错误等
     */
    public Claims parseToken(String token) {
        return Jwts.parser()
                .verifyWith(key)
                .build()
                .parseSignedClaims(token)
                .getPayload();
    }

    public long getRemainingMillis(Claims claims) {
        return Math.max(0, claims.getExpiration().getTime() - System.currentTimeMillis());
    }
}
```

**密码存储：BCrypt**（Spring Security 提供 `BCryptPasswordEncoder`，实现 `PasswordEncoder` 接口）：

```java
@Bean
public PasswordEncoder passwordEncoder() {
    return new BCryptPasswordEncoder();   // 默认强度 10；会自动生成随机盐
}
```

- `encoder.encode(rawPassword)` → 形如 `$2a$10$N9qo8uLOickgx2ZMRZoMyeIjZAgcfl7p92ldGxad68LJZdL17lhWy` 的哈希（`$2a$` 算法版本、`10` 代价因子、后面 22 字符盐 + 31 字符哈希）；
- `encoder.matches(rawPassword, encodedPassword)` → 布尔值（从存储的哈希里提取盐再算一次比较）；
- **不要用 MD5/SHA-256 直接存密码**（无盐、太快，彩虹表/GPU 爆破）；BCrypt 自带随机盐且计算慢（可调 cost 抗暴力破解）；
- 注册时 `encode`，登录时 `matches`，数据库永远存的是哈希。

## 6. Spring Security 6 架构与配置

**过滤器链（简化）**：

```text
HTTP 请求
  │
  ▼
DelegatingFilterProxy（把 Servlet 过滤交给 Spring Security 的 FilterChainProxy）
  │
  ├─ SecurityContextHolderFilter   （准备/清理 SecurityContext，它底层是 ThreadLocal）
  ├─ UsernamePasswordAuthenticationFilter（处理表单登录）
  ├─ ... 其他过滤器 ...
  ├─ Request Cache / CSRF / Session 管理等
  ├─ AuthorizationFilter（最后：根据 SecurityContext 里的 Authentication 判断有没有权限）
  ▼
DispatcherServlet -> Controller
```

- **`SecurityContextHolder`**：存放当前请求"已认证用户"的 `Authentication` 对象，默认使用 `ThreadLocal` 策略 —— 每个请求线程各自一份，Controller/Service 里随时可取当前用户。
- **`Authentication`**：`Principal`（谁，我们放 `memberId`）+ `Credentials`（凭证，认证后置空）+ `Authorities`（权限集合，如 `ROLE_MEMBER`、`ROLE_ADMIN`）。
- **`SecurityFilterChain`**：Spring Security 6 的配置方式 —— 声明一个 `@Bean` 返回 `SecurityFilterChain`（旧教程的 `WebSecurityConfigurerAdapter` 已在 Spring Security 6 中**移除**）。

**`SecurityConfig` 完整代码**：

```java
package com.milktea.planet.config;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.common.Result;
import com.milktea.planet.security.JwtAuthenticationFilter;
import com.milktea.planet.security.JwtUtils;
import jakarta.servlet.http.HttpServletResponse;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.http.HttpMethod;
import org.springframework.security.config.Customizer;
import org.springframework.security.config.annotation.method.configuration.EnableMethodSecurity;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configuration.EnableWebSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.config.http.SessionCreationPolicy;
import org.springframework.security.crypto.bcrypt.BCryptPasswordEncoder;
import org.springframework.security.crypto.password.PasswordEncoder;
import org.springframework.security.web.SecurityFilterChain;
import org.springframework.security.web.authentication.UsernamePasswordAuthenticationFilter;
import org.springframework.web.cors.CorsConfiguration;
import org.springframework.web.cors.CorsConfigurationSource;
import org.springframework.web.cors.UrlBasedCorsConfigurationSource;

import java.io.IOException;
import java.util.List;

@Configuration
@EnableWebSecurity
@EnableMethodSecurity            // 开启 @PreAuthorize / @PostAuthorize 注解式方法鉴权
public class SecurityConfig {

    private final JwtUtils jwtUtils;
    private final ObjectMapper objectMapper;

    public SecurityConfig(JwtUtils jwtUtils, ObjectMapper objectMapper) {
        this.jwtUtils = jwtUtils;
        this.objectMapper = objectMapper;
    }

    @Bean
    public SecurityFilterChain securityFilterChain(HttpSecurity http) throws Exception {
        // 注意：这里直接 new，而不是把 JwtAuthenticationFilter 标成 @Component 注入！
        // 否则 Spring Boot 会把它当作普通 Servlet Filter 再自动注册一遍，导致每个请求过滤两次。
        JwtAuthenticationFilter jwtFilter = new JwtAuthenticationFilter(jwtUtils);

        http
            // 1. 关闭 CSRF：无状态 JWT 放在 Authorization Header 中，不依赖 Cookie，浏览器不会自动携带 -> 不需要 CSRF Token
            //    （如果以后把 Token 放 Cookie，则必须重新开启 CSRF 防护）
            .csrf(AbstractHttpConfigurer::disable)
            // 2. 开启 CORS 支持（使用下方 corsConfigurationSource Bean）
            .cors(Customizer.withDefaults())
            // 3. 无状态：不创建也不使用 HttpSession
            .sessionManagement(session -> session.sessionCreationPolicy(SessionCreationPolicy.STATELESS))
            // 4. 路由级授权规则：★ 规则按声明顺序匹配，具体规则放前面，anyRequest 放最后
            .authorizeHttpRequests(auth -> auth
                .requestMatchers("/api/auth/**", "/actuator/health").permitAll()
                .requestMatchers(HttpMethod.GET, "/api/drinks/**").permitAll()      // 菜单公开可看
                .requestMatchers(HttpMethod.POST, "/api/drinks").hasRole("ADMIN")
                .requestMatchers(HttpMethod.PATCH, "/api/drinks/**").hasRole("ADMIN")
                .requestMatchers(HttpMethod.PUT, "/api/drinks/**").hasRole("ADMIN")
                .anyRequest().authenticated()                                       // 其他接口（下单/查订单/AI）都要登录
            )
            // 5. 把 JWT 过滤器加在用户名密码过滤器之前
            .addFilterBefore(jwtFilter, UsernamePasswordAuthenticationFilter.class)
            // 6. 认证/授权失败统一返回 JSON（异常发生在过滤器链，不会进 @RestControllerAdvice！）
            .exceptionHandling(ex -> ex
                .authenticationEntryPoint((request, response, authException) ->
                    writeJson(response, HttpServletResponse.SC_UNAUTHORIZED,
                            Result.error(401, "未登录或 Token 无效/已过期")))
                .accessDeniedHandler((request, response, accessDeniedException) ->
                    writeJson(response, HttpServletResponse.SC_FORBIDDEN,
                            Result.error(403, "没有权限执行该操作")))
            );

        return http.build();
    }

    private void writeJson(HttpServletResponse response, int status, Result<?> body) throws IOException {
        response.setStatus(status);
        response.setContentType("application/json;charset=UTF-8");
        response.getWriter().write(objectMapper.writeValueAsString(body));
    }

    @Bean
    public PasswordEncoder passwordEncoder() {
        return new BCryptPasswordEncoder();
    }

    /** 前端跨域访问配置（前后端分离时） */
    @Bean
    public CorsConfigurationSource corsConfigurationSource() {
        CorsConfiguration config = new CorsConfiguration();
        config.setAllowedOriginPatterns(List.of("http://localhost:*", "https://*.milktea.example.com"));
        config.setAllowedMethods(List.of("GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"));
        config.setAllowedHeaders(List.of("*"));
        config.setAllowCredentials(false);      // 使用 Authorization Header 而非 Cookie
        config.setMaxAge(3600L);
        UrlBasedCorsConfigurationSource source = new UrlBasedCorsConfigurationSource();
        source.registerCorsConfiguration("/**", config);
        return source;
    }
}
```

> **为什么 `hasRole("ADMIN")` 对应权限名要叫 `ROLE_ADMIN`？** Spring Security 的 `hasRole("ADMIN")` 会自动补前缀 `ROLE_`；`hasAuthority("ADMIN")` 则不补。我们签发时把 `role=ADMIN` 写进 Token，过滤器转成 `new SimpleGrantedAuthority("ROLE_" + role)`，两边就对齐了。不一致会 403。

**`JwtAuthenticationFilter`（核心：每次请求验证 Token 并恢复登录态）**：

```java
package com.milktea.planet.security;

import io.jsonwebtoken.Claims;
import io.jsonwebtoken.ExpiredJwtException;
import io.jsonwebtoken.JwtException;
import jakarta.servlet.FilterChain;
import jakarta.servlet.ServletException;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletResponse;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.http.HttpHeaders;
import org.springframework.security.authentication.UsernamePasswordAuthenticationToken;
import org.springframework.security.core.authority.SimpleGrantedAuthority;
import org.springframework.security.core.context.SecurityContextHolder;
import org.springframework.security.web.authentication.WebAuthenticationDetailsSource;
import org.springframework.web.filter.OncePerRequestFilter;

import java.io.IOException;
import java.util.List;

/**
 * 每个 HTTP 请求只执行一次：从 Authorization: Bearer xxx 解析 Token，
 * 验证通过后把 Authentication 放入 SecurityContextHolder。
 * 注意：这个类不要加 @Component（由 SecurityConfig 手动 new 并加入过滤器链，避免被 Boot 重复注册）。
 */
public class JwtAuthenticationFilter extends OncePerRequestFilter {

    private static final Logger log = LoggerFactory.getLogger(JwtAuthenticationFilter.class);
    private static final String BEARER_PREFIX = "Bearer ";
    private static final String AUTH_HEADER = HttpHeaders.AUTHORIZATION;

    private final JwtUtils jwtUtils;

    public JwtAuthenticationFilter(JwtUtils jwtUtils) {
        this.jwtUtils = jwtUtils;
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request,
                                    HttpServletResponse response,
                                    FilterChain filterChain) throws ServletException, IOException {
        String header = request.getHeader(AUTH_HEADER);

        // 只有带了 Bearer Token 才尝试认证；没带就继续走，让后面的授权规则决定是放行（公开接口）还是 401
        if (header != null && header.startsWith(BEARER_PREFIX)) {
            String token = header.substring(BEARER_PREFIX.length()).trim();
            try {
                Claims claims = jwtUtils.parseToken(token);        // 验签 + 校验过期
                Long memberId = Long.valueOf(claims.getSubject());
                String role = claims.get("role", String.class);
                // 可以在这里检查 Redis 黑名单（登出后的 Token 不允许通过）：第 18 课预留的逻辑
                // if (stringRedisTemplate.hasKey("milktea:jwt:blacklist:" + claims.getId())) { ...不设置认证... }
                var authorities = List.of(new SimpleGrantedAuthority("ROLE_" + role));
                var authentication = new UsernamePasswordAuthenticationToken(
                        memberId, null, authorities);        // principal = memberId, credentials = null
                authentication.setDetails(new WebAuthenticationDetailsSource().buildDetails(request));

                SecurityContextHolder.getContext().setAuthentication(authentication);
                log.debug("JWT 认证成功：memberId={}, role={}", memberId, role);
            } catch (ExpiredJwtException e) {
                SecurityContextHolder.clearContext();
                log.debug("JWT 已过期：{}", e.getMessage());
                // 不直接返回响应：继续走过滤器链，受保护接口会由 authenticationEntryPoint 返回 401
                // （这样公开接口即使带了过期 Token 也能正常访问）
            } catch (JwtException | IllegalArgumentException e) {
                SecurityContextHolder.clearContext();
                log.warn("非法 JWT：{}", e.getMessage());
            }
        }

        try {
            filterChain.doFilter(request, response);
        } finally {
            // 防御性清理：线程被复用时避免把登录态带到下一个请求（Spring 的 SecurityContextHolderFilter 也会清理）
            // 注意：在过滤链结束后清理即可，请求处理期间 Controller 仍能读到 SecurityContext
            SecurityContextHolder.clearContext();
        }
    }
}
```

> 等一下 —— 在 `finally` 里清理后，Controller 还能读到吗？**能**。因为 `filterChain.doFilter(...)` 是同步阻塞调用，Controller 执行完、响应写回之后才回到这里执行 finally；请求处理期间 SecurityContext 一直可读。请求结束清理正好防止线程池线程复用导致"上一个用户的身份串到下一个请求"（严重安全事故）。

## 7. 登录 / 注册接口与获取当前用户

**MemberMapper 补充方法**：

```java
@Mapper
public interface MemberMapper {
    Member selectByPhone(@Param("phone") String phone);
    int countByPhone(@Param("phone") String phone);
    int insert(Member member);                 // useGeneratedKeys 回填 id
    Member selectById(@Param("id") Long id);
}
```

**DTO**：

```java
public record LoginRequest(
        @NotBlank(message = "手机号不能为空")
        @Pattern(regexp = "^1[3-9]\\d{9}$", message = "手机号格式不正确")
        String phone,

        @NotBlank(message = "密码不能为空")
        String password
) {}

public record LoginResponse(
        String token,
        Long memberId,
        String name,
        String role
) {}
```

**AuthServiceImpl**：

```java
@Service
public class AuthServiceImpl implements AuthService {

    private final MemberMapper memberMapper;
    private final PasswordEncoder passwordEncoder;
    private final JwtUtils jwtUtils;

    public AuthServiceImpl(MemberMapper memberMapper, PasswordEncoder passwordEncoder, JwtUtils jwtUtils) {
        this.memberMapper = memberMapper;
        this.passwordEncoder = passwordEncoder;
        this.jwtUtils = jwtUtils;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public void register(RegisterRequest request) {
        if (memberMapper.countByPhone(request.phone()) > 0) {
            throw new BusinessException(409, "手机号已注册，请直接登录");
        }
        Member member = new Member();
        member.setPhone(request.phone());
        member.setName(request.name());
        member.setPasswordHash(passwordEncoder.encode(request.password()));  // 只存 BCrypt 哈希
        member.setRole("MEMBER");
        memberMapper.insert(member);
    }

    @Override
    public LoginResponse login(LoginRequest request) {
        Member member = memberMapper.selectByPhone(request.phone());
        // 统一模糊提示：不暴露"该手机号是否存在"，防止账号枚举
        if (member == null || !passwordEncoder.matches(request.password(), member.getPasswordHash())) {
            throw new BusinessException(401, "手机号或密码错误");
        }
        String token = jwtUtils.generateToken(member.getId(), member.getRole());
        return new LoginResponse(token, member.getId(), member.getName(), member.getRole());
    }
}
```

**AuthController**：

```java
@RestController
@RequestMapping("/api/auth")
public class AuthController {

    private final AuthService authService;

    public AuthController(AuthService authService) { this.authService = authService; }

    @PostMapping("/register")
    public Result<Void> register(@Valid @RequestBody RegisterRequest request) {
        authService.register(request);
        return Result.success();
    }

    @PostMapping("/login")
    public Result<LoginResponse> login(@Valid @RequestBody LoginRequest request) {
        return Result.success(authService.login(request));
    }
}
```

**Controller 中获取当前登录用户**（更新第 16 课写死的 `1L`）：

```java
@RestController
@RequestMapping("/api/orders")
public class OrderController {

    private final OrderService orderService;
    public OrderController(OrderService orderService) { this.orderService = orderService; }

    @PostMapping
    public Result<Order> create(@RequestBody @Valid CreateOrderRequest request,
                                @AuthenticationPrincipal Long memberId) {   // 从 SecurityContext 取 principal（就是 Token 里的 memberId）
        Order order = orderService.createOrder(memberId, request);
        return Result.success(order);
    }

    @GetMapping("/{id}")
    public Result<OrderDetailVO> detail(@PathVariable Long id, @AuthenticationPrincipal Long memberId) {
        return Result.success(orderService.getOrder(memberId, id));
    }
}
```

- **不要**从请求参数/请求体读取 `memberId` 来查订单 —— 否则攻击者把 `memberId=别人的` 一改就能看别人的订单（**IDOR / 水平越权**）；当前用户身份**只能**来自己验签的 Token。
- `@AuthenticationPrincipal` 在没登录时（公开接口）为 `null`；受保护接口由 `anyRequest().authenticated()` 保证一定登录。
- 也可以在 Service 里用 `SecurityContextHolder.getContext().getAuthentication()` 获取；更推荐显式参数传递，便于测试。

**方法级权限（角色鉴权）**：

```java
@Service
public class DrinkAdminServiceImpl implements DrinkAdminService {

    @PreAuthorize("hasRole('ADMIN')")       // 需要 @EnableMethodSecurity 开启；也可以在 SecurityConfig 配路由规则
    @Override
    public DrinkVO createDrink(CreateDrinkRequest request) { ... }
}
```

**测试（curl）**：

```bash
# 1. 注册
curl -X POST http://localhost:8080/api/auth/register \
  -H "Content-Type: application/json" \
  -d '{"phone":"13800000001","name":"小甜","password":"12345678"}'

# 2. 登录拿 token
TOKEN=$(curl -s -X POST http://localhost:8080/api/auth/login \
  -H "Content-Type: application/json" \
  -d '{"phone":"13800000001","password":"123456"}' | python -c "import sys,json; print(json.load(sys.stdin)['data']['token'])")
echo $TOKEN

# 3. 不带 Token 下单 -> 401
curl -i -X POST http://localhost:8080/api/orders -H "Content-Type: application/json" -d '{"drinkId":1,"quantity":1}'

# 4. 带 Token 下单 -> 200
curl -X POST http://localhost:8080/api/orders \
  -H "Content-Type: application/json" \
  -H "Authorization: Bearer $TOKEN" \
  -d '{"drinkId":1,"quantity":1}'

# 5. 普通会员访问管理员接口 -> 403
curl -i -X POST http://localhost:8080/api/drinks \
  -H "Content-Type: application/json" -H "Authorization: Bearer $TOKEN" \
  -d '{"name":"新品","category":"MILK_TEA","priceCents":1600,"stock":10}'

# 6. 公开菜单接口不带 Token -> 200
curl http://localhost:8080/api/drinks
```

## 8. 安全加固与进阶

| 话题 | 说明 |
| :--- | :--- |
| **HTTPS** | 生产必须 HTTPS，否则 Token 在网络上明文传输可被截获 |
| **Token 存储位置** | `localStorage` 简单但易受 XSS 窃取；`httpOnly + Secure + SameSite` Cookie 防 XSS 读取但要防 CSRF（需额外配置）。移动端/后端互调放安全存储 |
| **有效期与刷新** | Access Token 短（15~120 分钟）+ Refresh Token 长（7~30 天，可撤销/轮换）；本项目教学简化只用单个 2 小时 Token |
| **登出 / 踢下线** | 无状态 JWT 不能"删除"；用 Redis 黑名单记录 `jti`（或 `memberId + 签发时间`），TTL = 剩余有效期；过滤器验签后查黑名单 |
| **修改密码 / 封号** | 在用户表存 `token_version` 或 `password_changed_at`，签发时写入 Token；过滤器比对不一致就拒绝，实现"改密后旧 Token 全部失效" |
| **登录防爆破** | 登录接口按 IP/手机号限流（第 18 课 Redis 计数器），连续失败锁定；密码强度校验；不要把"用户不存在"和"密码错误"区分提示 |
| **越权防护** | 水平越权（查他人订单）：所有查询都带 `member_id = currentUser`；垂直越权（普通用户调管理接口）：`hasRole("ADMIN")` + `@PreAuthorize`；**永远不要信任前端传来的身份字段** |
| **敏感信息** | JWT Payload 可被解码：不放密码/身份证；日志不打印完整 Token；错误响应不回显堆栈 |
| **CORS** | 前后端分离时只允许可信源；`allowCredentials=true` 时不能配 `allowedOrigins("*")`（需用 `allowedOriginPatterns` 或明确域名） |
| **jjwt 算法** | 解析时用 `verifyWith(key)` 固定密钥/算法，拒绝 `alg=none` |
| **CSRF** | 无状态 Header Token 方案可关闭 CSRF；若改用 Cookie 存 Token，**必须重新启用 CSRF** |

**前端配合：Token 怎么存、怎么带、401 怎么处理（完整前端工程见第 26 课）**：

```text
① 登录成功：前端收到 data = { token, memberId, name, role }
   └─ 存 Token（本项目存 localStorage，键名 milktea_token；简单但需防 XSS）
   └─ 存展示用用户信息（name/role，仅用于 UI 显示，不能作为权限依据）

② 每个请求：Axios 请求拦截器读取 Token -> headers.Authorization = `Bearer ${token}`
   （不能用浏览器原生 EventSource 做流式对话的原因之一：它无法自定义 Authorization 头）

③ 收到 401（HTTP 状态码 401 或业务 code 401）：
   └─ 清除本地 Token + 用户信息
   └─ 跳转 /login?redirect=当前路由，登录成功后回到原页面
   └─ 提示“登录已过期，请重新登录”

④ 路由守卫（Vue Router beforeEach）：
   └─ 访问需要登录的页面且无 Token -> 重定向到 /login
   └─ 已登录访问 /login -> 重定向到首页
   └─ 注意：路由守卫只是体验优化，真正的鉴权永远在后端 SecurityFilterChain

⑤ 角色/越权：
   └─ 普通会员访问管理员接口，后端返回 403，前端拦截器提示“没有权限”
   └─ 查询订单接口后端已按当前 Token 的 memberId 校验归属（防 IDOR），前端不传 memberId
   └─ 不要因为 JWT Payload 可解码就信任其中的 role 做安全决策；更不要把敏感信息放 Payload

⑥ 登出：调用 /api/auth/logout 把 jti 加入 Redis 黑名单（可选），然后清空本地 Token/用户信息并跳登录页
```

> **Token 存哪里的权衡**：`localStorage` 实现简单、跨标签页共享，但一旦页面存在 XSS 就会被脚本读走（所以 AI 答案等富文本必须用 DOMPurify 消毒，且不要引入不可信第三方脚本）；`httpOnly + Secure + SameSite=Lax` Cookie 可以防 JS 读取，但浏览器会自动携带，需要 CSRF Token 防护。本项目前端采用 `localStorage + Authorization Header`，配套防 XSS 措施。

**Token 黑名单示意（登出接口）**：

```java
@PostMapping("/api/auth/logout")
public Result<Void> logout(HttpServletRequest request, @AuthenticationPrincipal Long memberId) {
    String header = request.getHeader("Authorization");
    if (header != null && header.startsWith("Bearer ")) {
        Claims claims = jwtUtils.parseToken(header.substring(7));   // 登出时 Token 已由过滤器验证过
        long ttlSeconds = jwtUtils.getRemainingMillis(claims) / 1000;
        if (ttlSeconds > 0) {
            stringRedisTemplate.opsForValue().set(
                "milktea:jwt:blacklist:" + claims.getId(), "1", Duration.ofSeconds(ttlSeconds));
        }
    }
    return Result.success();
}
```

在 `JwtAuthenticationFilter` 验签后加一行判断：`if (Boolean.TRUE.equals(redis.hasKey("milktea:jwt:blacklist:" + claims.getId()))) { 不设置认证 }`。

## 9. 本课踩坑速查

| 现象 / 坑 | 原因 | 解决 |
| :--- | :--- | :--- |
| 加了 security 依赖后所有接口都弹登录页/返回 401 默认页面 | Spring Security 默认保护一切并启用表单登录 | 配置 `SecurityFilterChain`，`permitAll()` 放行公开接口和 `/api/auth/**` |
| 登录接口本身被拦 | `/api/auth/**` 不在 permitAll 中或路由规则顺序不对 | 把 `permitAll` 规则放前面 |
| 管理员接口普通用户也能访问 | 规则顺序错（`GET /api/drinks/**` 等宽匹配放前面，或规则写错方法）；或 `hasRole` 和权限前缀不匹配 | 具体规则在前；确认权限为 `ROLE_ADMIN` |
| 管理员访问接口 403 但确实有 ADMIN 角色 | 只设了 `new SimpleGrantedAuthority("ADMIN")`，`hasRole` 要求 `ROLE_` 前缀 | 统一 `"ROLE_" + role` 或改用 `hasAuthority("ADMIN")` |
| 公开接口带失效 Token 也返回 401 | 过滤器解析失败直接写了响应 | 解析失败只清上下文继续 `chain.doFilter`；由授权规则决定 401 还是放行 |
| JWT 过滤器执行了两次 / 未登录请求被奇怪处理 | 过滤器是 `@Component` 又被 `addFilterBefore`，被 Boot 自动注册为 Servlet Filter | 不加 `@Component`，在配置里 `new`；或注册 `FilterRegistrationBean.setEnabled(false)` |
| 请求里拿到的不是当前用户 / 串号 | 用了单例 Bean 字段存用户；或没有清理 ThreadLocal | 用户身份放 `SecurityContextHolder` 每次请求设置并在结束后清理；不要用成员变量 |
| 401/403 返回的是默认 JSON/HTML 不是 `Result` | 异常在过滤器链中抛出，不进入 `@RestControllerAdvice` | 配置 `authenticationEntryPoint` / `accessDeniedHandler` 手写 JSON |
| `WeakKeyException: The signing key's size is ... bits` | 密钥太短（HS256 至少 32 字节） | 换 ≥32 字节随机密钥；`openssl rand -base64 48` |
| `ExpiredJwtException` 未处理导致 500 | 直接调 `parseToken` 没 catch | 捕获 `ExpiredJwtException`/`JwtException` 当作未认证 |
| jjwt 编译报错 `setSigningKey` 找不到 / `parseClaimsJws` 不存在 | 0.12.x 新版 API 变了 | 用 `.subject()/.signWith(key)` 和 `Jwts.parser().verifyWith(key).build().parseSignedClaims()`，或统一降到 0.11.5 |
| `WebSecurityConfigurerAdapter` 找不到 | Spring Security 6 移除了 | 用 `@Bean SecurityFilterChain` 新写法 |
| `antMatchers`/`authorizeRequests` 编译报错 | Spring Security 6 更换 API | `requestMatchers` / `authorizeHttpRequests` |
| 密码验证一直失败 | 注册时存了明文或用了 MD5；或 `matches(raw, encoded)` 参数顺序反了 | 注册 `encode`、登录 `matches(raw, encoded)`；统一用 BCrypt |
| 跨域报错 `No 'Access-Control-Allow-Origin' header` | 没配 CORS / 预检 OPTIONS 被拦 | 配 `CorsConfigurationSource` + `http.cors()`；OPTIONS 放行 |
| 前端把 Token 放自定义 Header 后 CSRF 需要吗？ | 浏览器不会自动给 Cross-Site 请求加 `Authorization` 头 | Header 方案可禁用 CSRF；Cookie 方案必须开启 |
| 用 `@AuthenticationPrincipal` 拿到 null | 接口是 permitAll 且没带 Token，或 principal 类型设置成了别的（如 UserDetails） | 确认过滤器设置的 principal 是 `Long memberId`；公开接口判空 |

## 10. 本课小结与思考

- 认证确认"你是谁"，授权确认"你能做什么"；Session 有状态需共享，JWT 自包含无状态易扩展，但无法自然撤销。
- JWT = Header.Payload.Signature（Base64URL，**不是加密**）；签名防篡改，Token 被盗可冒充 → HTTPS + 短有效期 + 黑名单；密钥 ≥ 32 字节且保密。
- 密码用 BCrypt `encode`/`matches` 存储校验；密码哈希/敏感数据不进日志和响应。
- Spring Security 6 配置：`SecurityFilterChain` Bean + `authorizeHttpRequests`（规则从具体到宽泛）+ `SessionCreationPolicy.STATELESS` + 无状态可关闭 CSRF + `authenticationEntryPoint`/`accessDeniedHandler` 返回统一 JSON。
- JWT 过滤器继承 `OncePerRequestFilter`，解析 `Bearer Token`，构造 `UsernamePasswordAuthenticationToken(principal, null, authorities)` 放入 `SecurityContextHolder`；不要重复注册过滤器，请求结束后清理上下文。
- 权限：`ROLE_` 前缀对应 `hasRole`；`@EnableMethodSecurity` + `@PreAuthorize`；当前用户 ID 来自 Token，绝不信任前端传参（防 IDOR）；`@AuthenticationPrincipal Long memberId` 是最简写法。

**课后思考题**：

1. JWT Payload 里放 `"role":"ADMIN"`，黑客能不能自己改？为什么？→ 能看到但不能有效修改：改动后签名校验会失败（没有密钥无法重算 HMAC）。但如果密钥泄露就能伪造。
2. 为什么请求结束后要 `SecurityContextHolder.clearContext()`？→ SecurityContext 默认是 ThreadLocal，Tomcat 线程池会复用线程；不清理可能让下一个请求（可能未登录）读到上一个请求的认证信息，造成身份串号。
3. `@Autowired` 注入 `SecurityContextHolder` 行不行？→ 不行，它是静态工具类不是 Bean；用 `SecurityContextHolder.getContext().getAuthentication()`。
4. 如果用户修改密码后想让旧 Token 立即失效，有哪几种做法？→ ① Redis 黑名单记录所有旧 Token 的 jti；② 用户表存 `token_version`，签发时写入、校验时比对，改密时 `version+1`；③ 记录 `password_changed_at`，Token 的 `iat` 早于它则拒绝（需允许微小时间误差）。
5. 配置里给 `/api/drinks/**` 的 GET 请求配了 `permitAll`，为什么 `POST /api/drinks` 还能限制为 ADMIN？→ 因为那条规则只匹配 `HttpMethod.GET`，POST 请求不会命中它，会继续往下匹配到 `requestMatchers(HttpMethod.POST, "/api/drinks").hasRole("ADMIN")`；如果写成不限方法（只写路径 `/api/drinks/**`）的 `permitAll`，它就会先放行所有方法（包括 POST），后面的 ADMIN 规则永远轮不到 —— 所以按方法限定的规则顺序可以灵活，但宽泛的"全方法放行"规则一定要放在具体的受限规则之后。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
