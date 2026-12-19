# 第 1 课：Java 简介、环境搭建与 Hello World

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：这是第一课 · ➡️ 下一课：[第 2 课：变量、数据类型与运算符](02-第2课-变量数据类型与运算符.md)

> 🎬 **项目进度**：在屏幕中央打印出「奶茶星球」的招牌，完成项目的"第一声啼哭"。
>
> 🎯 **本课目标**：搞懂 Java 程序怎么从源码变成运行结果；配好 JDK；写出第一个 Java 类；理解 Python 转 Java 的思维差异。

## 1. 核心概念：Java 世界的三个"泡泡"

| 概念 | 一句话理解 | 包含什么 | 生活类比 |
| :--- | :--- | :--- | :--- |
| **JVM**（Java Virtual Machine） | 执行字节码的"翻译官" | 类加载器、运行时数据区、执行引擎、垃圾回收器 | 一台万能插座转换器 |
| **JRE**（Java Runtime Environment） | 运行 Java 程序的最小环境 | JVM + 核心类库（如 `java.lang`、`java.util`） | 已经装好系统的手机 |
| **JDK**（Java Development Kit） | 开发 Java 程序的完整工具包 | JRE + 编译器 `javac` + `javap`/`jar`/`jshell` 等开发工具 | 手机 + 工厂流水线 |

- **包含关系**：`JDK ⊃ JRE ⊃ JVM`。
- **一句话记住**：**写代码装 JDK，跑程序有 JRE 就行，真正执行靠 JVM。**
- **为什么能"一次编写，到处运行"（Write Once, Run Anywhere）**：`javac` 不直接生成机器码，而是生成**平台无关的字节码 `.class`**；每个操作系统上装不同的 JVM，由 JVM 把同一份字节码解释/即时编译（JIT）成当前 CPU 的机器码。
- **现代补充**：从 Java 9 开始，JDK 模块化，不再单独发布"JRE 安装包"；JDK 21 是当前主流 LTS 版本，安装了 JDK 之后 `java`、`javac`、`jshell`、`jcmd` 全都有。

## 2. 编译与运行流程

```text
MilkTeaPlanet.java  (源码：人类可读)
        │  javac MilkTeaPlanet.java   （编译器：javac 在 JDK 里）
        ▼
MilkTeaPlanet.class (字节码：JVM 可读，平台无关)
        │  类加载器加载 -> 字节码校验 -> 解释器/JIT 编译
        ▼
    JVM 执行 -> 运行结果
```

- 编译命令：`javac MilkTeaPlanet.java`
- 运行命令：`java MilkTeaPlanet`（**传类名，不带 `.class` 后缀**）
- 小技巧：`java MilkTeaPlanet.java` 可以直接运行单个源文件（Java 11+ 单文件源码启动），适合写小脚本，但不适合正式项目。

**底层一瞥：字节码长什么样？**

```bash
javap -c MilkTeaPlanet.class      # 反编译查看字节码
```

```text
public static void main(java.lang.String[]);
  Code:
     0: getstatic     #7   // Field java/lang/System.out:Ljava/io/PrintStream;
     3: ldc           #13  // String Hello, MilkTea Planet!
     5: invokevirtual #19  // Method java/io/PrintStream.println:(Ljava/lang/String;)V
     8: return
```

你看，`System.out.println(...)` 在字节码里就是三步：**取静态字段 `out` → 加载常量字符串 → 调用虚方法 `println` → 返回**。后面学 JVM 内存和动态绑定的时候，我们还会回来看这行字节码。

## 3. 环境搭建与第一个程序

**安装 JDK 21 后验证**（Windows PowerShell / CMD / Git Bash 均可）：

```bash
java -version        # 应输出类似 openjdk version "21.x"
javac -version       # 应输出 javac 21.x
echo $JAVA_HOME      # 应指向 JDK 安装根目录
```

配置要点：设置环境变量 `JAVA_HOME` 指向 JDK 根目录，并把 `%JAVA_HOME%\bin` 加进 `PATH`；改完要**新开终端**才生效。

**项目第一个类 `MilkTeaPlanet.java`：**

```java
public class MilkTeaPlanet {
    public static void main(String[] args) {
        System.out.println("========================================");
        System.out.println("        🧋 欢迎来到 奶茶星球 MilkTea Planet");
        System.out.println("        今日招牌：波霸奶茶 / 柠檬茶 / 生椰拿铁");
        System.out.println("========================================");
    }
}
```

## 4. 五条铁律（编译器和 JVM 只认这些）

1. **`public` 类的类名必须与文件名完全一致（区分大小写）**：`public class MilkTeaPlanet` 只能放在 `MilkTeaPlanet.java` 里。
2. **入口方法签名固定为 `public static void main(String[] args)`**，JVM 启动器硬编码查找这个签名。
   - `public`：JVM 要能访问它；
   - `static`：JVM 启动时还没有创建任何对象，必须能直接通过类调用；
   - `void`：JVM 启动后不接收 main 的返回值（返回值用 `System.exit(code)` 表达）；
   - `String[] args`：接收命令行参数，例如 `java MilkTeaPlanet 珍珠 大杯` 时 `args = ["珍珠", "大杯"]`。
3. **每条语句以分号 `;` 结尾**，代码块用 `{ }` 包裹。
4. **Java 区分大小写**：`String` 不是 `string`，`main` 不是 `Main`。
5. **命名规范**：
   - 类名：大驼峰 `MilkTeaPlanet`；
   - 方法 / 变量名：小驼峰 `totalPrice`、`orderId`；
   - 常量：全大写 + 下划线 `MAX_STOCK`；
   - 包名：全小写 + 反向域名 `com.milktea.planet`。

**课后思考题解析**：

- **把 `main` 写成 `Main`**：编译能过（它只是个普通静态方法），但运行时报 `Main method not found in class ...`，因为 JVM 启动器只认小写 `main`。
- **文件叫 `milkTeaPlanet.java`，类名是 `MilkTeaPlanet`**：编译报错 `class MilkTeaPlanet is public, should be declared in a file named MilkTeaPlanet.java`。若去掉 `public`（包私有类），文件名可以随意，但编译产物仍然叫 `MilkTeaPlanet.class`，运行仍是 `java MilkTeaPlanet`。
- **为什么一个 Java 文件里只能有一个 public 顶层类？** 因为编译产物 `类名.class` 需要能被类加载器按类名找到，而 public 类的对外可见入口与文件名绑定。一个文件可以有多个非 public 类，但只能有一个 public 顶层类。

## 5. Python 转 Java 核心差异

| 维度 | Python | Java |
| :--- | :--- | :--- |
| 执行方式 | 解释执行字节码（CPython） | 先编译为字节码，再由 JVM 解释 + JIT 执行 |
| 类型系统 | 动态类型（运行时才检查） | 静态强类型（编译期检查，必须声明类型） |
| 代码组织 | 顶层语句可独立运行 | **所有代码都必须写在类里** |
| 文件名约束 | 随意 | `public` 类必须与文件同名 |
| 语句结束 | 靠缩进 | 分号 `;`，缩进只为可读性 |
| 入口 | 任意脚本从上到下执行 | `public static void main(String[] args)` |
| 空值 | `None` | `null`（引用类型），`NullPointerException` 是常见大坑 |
| 运行平台 | 装 Python 解释器即可 | 装 JVM 即可，字节码跨平台 |

> **思维切换**：Python 像是在白纸上随手写便签；Java 像是在盖一栋有图纸（类）、有编号（类型）的大楼。一开始会觉得"啰嗦"，但这些约束会在项目变大时帮你把大量错误挡在编译期。

## 6. 本课踩坑速查

| 现象 | 原因 | 解决 |
| :--- | :--- | :--- |
| `javac` 不是内部或外部命令 | PATH 没配好或没重开终端 | 配 `JAVA_HOME` + `%JAVA_HOME%\bin`，新开终端 |
| `class X is public, should be in X.java` | 文件名与 public 类名不一致 | 统一为完全一致的名字 |
| `Main method not found` | `main` 大小写或签名写错 | 严格写 `public static void main(String[] args)` |
| 中文乱码 | 源文件与终端编码不一致 | 编译加 `-encoding UTF-8`，或项目统一 UTF-8 |
| 运行 `java MilkTeaPlanet.class` 报错 | `java` 命令接收的是类名 | 写成 `java MilkTeaPlanet` |

## 7. 本课小结与思考

- JDK 管开发、JRE 管运行、JVM 管执行；源码 → 字节码 → JVM 执行。
- `public` 类同名文件 + `main` 固定签名 + 分号结尾，是 Java 的"交通规则"。
- **动手**：用 `javap -c` 看看自己写的 `MilkTeaPlanet.class`，试着找到 `System.out` 对应的字节码指令。

**延伸思考**：把 `String[] args` 改成 `String args` 会怎样？（提示：`String` 不是数组，JVM 找不到 `main(String[])` 方法，编译能过但运行报 `Main method not found`。）

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
