# 第 12 课：Java 8 新特性（Lambda 与 Stream API）—— 报表引擎

> 🧭 [总目录](../README.md) · [模块导读](README.md) · ⬅️ 上一课：[第 11 课：反射（Reflection）—— 框架的灵魂](11-第11课-反射.md) · ➡️ 下一课：[第 13 课：MySQL 基础与 JDBC](../03-模块三-数据库与持久化/13-第13课-MySQL基础与JDBC.md)

> 🎬 **项目进度**：老板要看「奶茶星球」经营日报：哪些饮品卖得最好？各分类营收多少？会员每单平均消费？高价饮品清单？用 for 循环写又臭又长还容易写错下标 —— 用 Lambda + Stream 把"要什么"声明出来，代码像 SQL 一样清晰。
>
> 🎯 **本课目标**：理解函数式接口与 Lambda 的本质；掌握方法引用、Stream 三段式流水线、常用中间/终端操作、`Collectors` 分组聚合、数值流；理解惰性求值；避开 Stream 常见坑；知道 parallelStream 什么时候能用。

## 1. Lambda 表达式的诞生：从匿名内部类到"箭头"

**需求**：给菜单按价格从高到低排序。

```java
// Java 8 之前：匿名内部类，5 行只为表达"按价格降序"
menu.sort(new Comparator<Drink>() {
    @Override
    public int compare(Drink a, Drink b) {
        return Long.compare(b.getPriceCents(), a.getPriceCents());
    }
});

// Java 8 Lambda：一行核心逻辑
menu.sort((a, b) -> Long.compare(b.getPriceCents(), a.getPriceCents()));

// 再进一步：Comparator 工具 + 方法引用
menu.sort(Comparator.comparingLong(Drink::getPriceCents).reversed());
```

**Lambda 的本质**：**一段可以传递的匿名函数**。它不是一个独立的对象，而是**函数式接口实例**的简写 —— 编译器把 `(a, b) -> ...` 编译成实现某个函数式接口的类实例（Java 8 用 `invokedynamic` + `LambdaMetafactory` 动态生成，避免像匿名内部类那样每个都生成一个 `.class` 文件）。

**函数式接口（Functional Interface）**：**有且仅有一个抽象方法**的接口（`default`、`static` 方法不算）。可以用 `@FunctionalInterface` 注解让编译器检查。

```java
@FunctionalInterface
public interface DiscountPolicy {
    long apply(long originalCents);   // 唯一抽象方法
}

DiscountPolicy memberDiscount = cents -> cents * 9 / 10;   // Lambda 实现
DiscountPolicy fixedDiscount = cents -> Math.max(0, cents - 300);  // 满减 3 元
System.out.println(memberDiscount.apply(1550));   // 1395
```

**Lambda 语法形态**：

| 场景 | 写法 |
| :--- | :--- |
| 无参数 | `() -> System.out.println("下单")` |
| 一个参数（类型可推断，括号可省） | `x -> x * 2` |
| 多个参数 | `(a, b) -> a + b` |
| 显式声明参数类型 | `(int a, int b) -> a + b`（有类型时括号必须写） |
| 多行方法体（有 return 就要写 return） | `(a, b) -> { long s = a + b; return s; }` |
| 单表达式作为返回值 | `(a, b) -> a + b`（自动 return） |

**变量捕获**：Lambda 可以读取外部**局部变量**，但该变量必须是 `final` 或**事实不可变（effectively final）**：

```java
long rate = 9;                      // 没再改过 -> effectively final
DiscountPolicy p = cents -> cents * rate / 10;   // ✅ 可以捕获

long rate2 = 9;
rate2 = 8;                          // 被重新赋值
// DiscountPolicy p2 = cents -> cents * rate2 / 10;  // ❌ 编译报错：rate2 必须是 final 或 effectively final
```

- **为什么？** Lambda 可能在其他线程、对象销毁后才执行；它捕获的是变量值的**副本**（编译时把 `rate` 作为参数传给 lambda 生成的 factory 方法并存在实例字段里）。如果允许修改，就会出现"到底以哪个值为准"的歧义。
- **成员变量 / 静态变量**没有这个限制（通过 `this` 访问当前对象字段），但同样要小心并发修改。
- **Lambda 里的 `this`**：指向**创建 Lambda 的外围对象**，不是 Lambda 自己（匿名内部类里的 `this` 指向匿名类实例）—— 这是两者一个重要区别。

## 2. 内置四大函数式接口与变形

Java 8 在 `java.util.function` 里准备好了常用函数式接口，不用自己定义：

| 接口 | 方法签名 | 含义 | 常见用途 |
| :--- | :--- | :--- | :--- |
| `Function<T, R>` | `R apply(T t)` | 转换：T → R | `map(Drink::getName)` |
| `Predicate<T>` | `boolean test(T t)` | 判断 | `filter(d -> d.getPriceCents() > 1500)` |
| `Consumer<T>` | `void accept(T t)` | 消费，无返回 | `forEach(System.out::println)` |
| `Supplier<T>` | `T get()` | 供给，无输入 | `orElseGet(() -> new MilkTea(...))` |
| `BiFunction<T,U,R>` | `R apply(T t, U u)` | 两输入转换 | `Map.merge(key, 1, Integer::sum)`? 实际 `BiFunction` 合并 |
| `UnaryOperator<T>` | `T apply(T t)` | 输入输出同类型 | `replaceAll(String::toUpperCase)` |
| `BinaryOperator<T>` | `T apply(T a, T b)` | 两个同类输入归约 | `reduce(0L, Long::sum)` |
| 基本类型特化 | `IntPredicate`、`LongFunction`、`ToIntFunction<T>` 等 | 避免装箱拆箱 | `mapToLong`, `mapToInt` |

**`Predicate` 组合方法**：

```java
Predicate<Drink> expensive = d -> d.getPriceCents() > 1500;
Predicate<Drink> milkTea = d -> "奶茶".equals(d.getCategory());

Predicate<Drink> expensiveMilkTea = expensive.and(milkTea);      // 且
Predicate<Drink> cheapOrMilkTea = expensive.negate().or(milkTea); // 非 / 或
Predicate<Drink> notExpensive = Predicate.not(expensive);         // Java 11+
```

**`Function` 组合**：

```java
Function<Drink, String> name = Drink::getName;
Function<String, String> upper = String::toUpperCase;
Function<Drink, String> upperName = name.andThen(upper);   // 先 name 再 upper
Function<Drink, String> upperName2 = upper.compose(name);  // 先 name 再 upper
```

## 3. 方法引用（Method Reference）：Lambda 的"缩写"

当 Lambda 只是"调用某个已有方法"时，可以进一步简化为 `::`：

```java
// ① 静态方法引用： 类名::静态方法名
Function<String, Integer> parse = Integer::parseInt;            // s -> Integer.parseInt(s)

// ② 实例方法引用（绑定对象）：对象::实例方法名
PrintStream out = System.out;
Consumer<String> print = out::println;                           // s -> out.println(s)

// ③ 未绑定实例方法引用：类名::实例方法名（第一个参数作为调用者）
Function<Drink, String> getName = Drink::getName;                // d -> d.getName()
// 等价于 BiFunction? 看签名：Function<Drink,String> 中 Drink 就是调用者
Function<String, Integer> len = String::length;                  // s -> s.length()

// ④ 构造器引用：类名::new
Supplier<MilkTea> noArg = MilkTea::new;                          // () -> new MilkTea()
Function<String, String> copy = String::new;                     // s -> new String(s)
BiFunction<String, Long, MilkTea> ctor = MilkTea::new;           // (n, p) -> new MilkTea(n, p)

// ⑤ 数组构造器引用：数组类型::new
IntFunction<String[]> arrayMaker = String[]::new;                // n -> new String[n]
```

> 方法引用的准绳：**参数列表和返回值能对上**就行；编译器自动适配。注意"未绑定实例方法引用"看起来不像调用 `d.getName()`，其实是把第一个参数当成了 `this`。

## 4. Stream 流水线：像 SQL 一样写集合处理

**一句话理解 Stream**：对集合元素进行**声明式、流水线式**处理的 API —— **只描述"要做什么"，不写"怎么循环"**。

```java
// 需求：菜单里价格 > 12 元的饮品，取名字、去重、按字母排序、取前 3 个
List<String> result = menu.stream()                    // ① 创建流
        .filter(d -> d.getPriceCents() > 1200)         // ② 中间操作：过滤
        .map(Drink::getName)                           //    中间操作：转换
        .distinct()                                    //    中间操作：去重（依赖 equals/hashCode）
        .sorted()                                      //    中间操作：排序
        .limit(3)                                      //    中间操作：截断
        .collect(Collectors.toList());                 // ③ 终端操作：触发执行并收集结果
```

**Stream 的四大铁律**：

1. **Stream 不是数据结构**，不保存元素，只是"操作管道"；它包装数据源（集合、数组、文件、生成器）；
2. **不修改原数据源**（`filter/map` 生成新流/新结果，原集合不动）；
3. **惰性求值**：中间操作只是记录操作步骤，**只有终端操作才会真正执行**；没有终端操作什么都不发生；
4. **一次性**：一个 Stream 只能使用一次，终端操作后流关闭，再操作抛 `IllegalStateException: stream has already been operated upon or closed`。

**惰性求值验证实验**：

```java
Stream.of("波霸", "柠檬", "生椰")
        .filter(s -> {
            System.out.println("执行过滤：" + s);    // 不打印！没有终端操作
            return true;
        });
// 什么都不会输出

Stream.of("波霸", "柠檬", "生椰")
        .peek(s -> System.out.println("peek：" + s))   // 调试用：观察流水线经过的元素
        .filter(s -> s.contains("椰"))
        .findFirst();                                  // 终端操作才执行；且短路：找到第一个后后面不再处理
```

**中间操作（返回 Stream，可链式；全部惰性）**：

| 操作 | 说明 | 示例 |
| :--- | :--- | :--- |
| `filter(Predicate)` | 保留满足条件的元素 | `.filter(d -> d.getPriceCents() > 1000)` |
| `map(Function)` | 一对一转换 | `.map(Drink::getName)` |
| **`flatMap(Function)`** | 一对一转换后**摊平**多个流 | 订单列表 → 所有订单项的流 |
| `distinct()` | 去重（按 `equals/hashCode`） | `.map(Drink::getName).distinct()` |
| `sorted()` / `sorted(Comparator)` | 自然排序 / 指定比较器 | `.sorted(Comparator.comparingLong(...))` |
| `limit(n)` / `skip(n)` | 前 n 个 / 跳过前 n 个 | 分页：`.skip((page-1)*size).limit(size)` |
| `peek(Consumer)` | 偷看元素，调试用（不要用它做业务副作用） | `.peek(System.out::println)` |
| `takeWhile(p)` / `dropWhile(p)`（Java 9） | 有序流中截取满足/跳过不满足的前缀 | 遇到第一个不满足就停 |
| `mapToInt / mapToLong / mapToDouble` | 专用数值流，避免装箱 | `.mapToLong(Drink::getPriceCents)` |

**`flatMap` 演示**（最有用也最容易混的中间操作）：

```java
List<List<String>> nested = List.of(
        List.of("波霸奶茶", "生椰拿铁"),
        List.of("满杯柠檬茶", "波霸奶茶")       // 波霸奶茶重复出现
);

List<String> flat = nested.stream()
        .flatMap(List::stream)                  // 每个 List 变成流，再合并在一个大流里
        .distinct()
        .toList();                              // Java 16+ 便捷方法（返回不可变 List）
System.out.println(flat);                       // [波霸奶茶, 生椰拿铁, 满杯柠檬茶]
```

**终端操作（返回结果或产生副作用，触发流水线执行）**：

| 操作 | 返回 | 说明 |
| :--- | :--- | :--- |
| `collect(Collector)` | 集合/Map/字符串等 | 最常用，配合 `Collectors` 工具类 |
| `toList()`（Java 16） | 不可变 `List` | 比 `collect(Collectors.toList())` 简洁；`Collectors.toList()` 一般可变 |
| `forEach(Consumer)` | void | 遍历；顺序在并行流中不保证 |
| `count()` | long | 计数 |
| `reduce(...)` | Optional / T | 归约：把所有元素合并成一个值 |
| `min(Comparator)` / `max` | Optional | 最小/最大 |
| `anyMatch / allMatch / noneMatch` | boolean | 短路判断（存在一个满足 / 全部满足 / 全不满足） |
| `findFirst()` / `findAny()` | Optional | 找第一个 / 任意一个（并行流推荐用 findAny 更高效） |
| `sum() / average() / summaryStatistics()` | 数值 | 仅在数值流上可用 |

## 5. `Collectors` 高级用法：分组、聚合、连接

这是 Stream 在业务里最高频的部分，几乎等于 SQL 的 `GROUP BY` + 聚合函数：

```java
// 假设：
record OrderItem(String drinkName, String category, long unitPriceCents, int quantity) {
    long subtotalCents() { return unitPriceCents * quantity; }
}
record Order(long id, String memberPhone, String status, List<OrderItem> items, LocalDate date) {}
```

```java
List<Order> orders = loadOrders();   // 从“数据库”读出来的订单列表（模拟）

// ① 只关心今天已支付订单的所有订单项
List<OrderItem> paidItems = orders.stream()
        .filter(o -> "PAID".equals(o.status()))
        .flatMap(o -> o.items().stream())
        .toList();

// ② 按分类分组，统计各分类的销售额（分）
Map<String, Long> revenueByCategory = paidItems.stream()
        .collect(Collectors.groupingBy(
                OrderItem::category,                            // 分组依据
                Collectors.summingLong(OrderItem::subtotalCents) // 下游聚合
        ));

// ③ 按饮品聚合销量，找出前 3 名（畅销榜）
List<String> topDrinks = paidItems.stream()
        .collect(Collectors.groupingBy(
                OrderItem::drinkName,
                Collectors.summingInt(OrderItem::quantity)))
        .entrySet().stream()
        .sorted(Map.Entry.<String, Integer>comparingByValue().reversed()
                .thenComparing(Map.Entry.comparingByKey()))
        .limit(3)
        .map(Map.Entry::getKey)
        .toList();

// ④ 统计每个分类的订单项数量、总销量、平均单价、总营收（多级聚合一次搞定）
Map<String, String> summaryByCategory = paidItems.stream()
        .collect(Collectors.groupingBy(
                OrderItem::category,
                Collectors.collectingAndThen(
                        Collectors.summarizingLong(OrderItem::subtotalCents),
                        s -> String.format("项数=%d 总营收=¥%.2f 最大单=¥%.2f",
                                s.getCount(), s.getSum() / 100.0, s.getMax() / 100.0))));

// ⑤ 订单金额分组（按天）与订单数：Map<LocalDate, Long>
Map<LocalDate, Long> ordersPerDay = orders.stream()
        .collect(Collectors.groupingBy(Order::date, Collectors.counting()));

// ⑥ 区间：订单金额是否 ≥ 3000 分（低频 SQL HAVING 或 partition）
Map<Boolean, List<Order>> vipOrNormal = orders.stream()
        .collect(Collectors.partitioningBy(
                o -> o.items().stream().mapToLong(OrderItem::subtotalCents).sum() >= 3000));

// ⑦ 转 Map（注意 Key 不能重复；重复需提供合并函数）
Map<Long, Order> orderById = orders.stream()
        .collect(Collectors.toMap(Order::id, o -> o, (old, neo) -> neo));

// 按分类取饮品名称（下游 mapping + joining）
Map<String, String> namesByCategory = menu.stream()
        .collect(Collectors.groupingBy(
                Drink::getCategory,
                Collectors.mapping(Drink::getName, Collectors.joining("、", "[", "]"))));

// ⑧ 统计：总营收、平均每单、最高单笔、总件数
long totalRevenue = paidItems.stream().mapToLong(OrderItem::subtotalCents).sum();
double avgPrice = paidItems.stream().mapToLong(OrderItem::unitPriceCents).average().orElse(0.0);
LongSummaryStatistics stats = paidItems.stream()
        .mapToLong(OrderItem::subtotalCents)
        .summaryStatistics();
System.out.printf("总营收=¥%.2f 最大=¥%.2f 最小=¥%.2f 笔数=%d 平均=¥%.2f%n",
        totalRevenue / 100.0, stats.getMax() / 100.0, stats.getMin() / 100.0,
        stats.getCount(), avgPrice / 100.0);
```

**`reduce` 归约**（面试常考）：

```java
// 1 + 2 + ... + 10 中偶数的平方和
int sum = IntStream.rangeClosed(1, 10)       // 1..10
        .filter(n -> n % 2 == 0)              // 2,4,6,8,10
        .map(n -> n * n)                      // 4,16,36,64,100
        .sum();                               // 220

// 用 reduce 实现：identity=0，acc=累加器，combiner=并行合并器
int sum2 = IntStream.rangeClosed(1, 10)
        .filter(n -> n % 2 == 0)
        .map(n -> n * n)
        .reduce(0, Integer::sum);             // 220

// 无初始值：可能为空 -> 返回 Optional
Optional<String> longest = List.of("波霸", "生椰拿铁", "柠檬").stream()
        .reduce((a, b) -> a.length() >= b.length() ? a : b);
System.out.println(longest.orElse("无"));      // 生椰拿铁

// 并行归约的 combiner 用途（带三参数版本：identity, accumulator, combiner）
// 单线程/顺序流用两参数版本即可
```

## 6. `Optional`：优雅处理"可能没有"

```java
// 从 Map 里找一个饮品名
Optional<String> findName(String code) {
    return Optional.ofNullable(menuByCode.get(code)).map(Drink::getName);
}

String display = findName("B01")
        .map(n -> "【" + n + "】")
        .orElse("今日售罄");                       // 有就转换格式，没有给默认
name.ifPresentOrElse(
        System.out::println,
        () -> System.out.println("该饮品不存在"));
String mustExist = findName("B01").orElseThrow(() -> new IllegalArgumentException("饮品不存在"));

// 链式防空（map 遇到 null 自动变 empty，不会 NPE）
Optional<String> upper = findName("B01")
        .filter(n -> !n.isBlank())
        .map(String::toUpperCase);
```

- **创建**：`Optional.of(x)`（x 不能为 null，否则 NPE）、`Optional.ofNullable(x)`、`Optional.empty()`。
- **取出**：`orElse(默认值)`、`orElseGet(Supplier)`（惰性）、`orElseThrow()`、`get()`（不推荐：空会抛 `NoSuchElementException`）。`orElseGet` 与 `orElse` 区别：`orElse(new MilkTea())` 无论有没有值都会构造对象；`orElseGet(() -> new MilkTea())` 为空才构造。
- **规范**：`Optional` 主要用于**返回值**表达"可能没有"；**不要用作字段、方法参数、集合元素**（Serializable、增加理解负担、集合本身就有空语义）。

## 7. `Comparator`：多字段排序

```java
// 价格从高到低；同价按名称字母序；名称相同的按价格（演示）
menu.sort(Comparator
        .comparingLong(Drink::getPriceCents).reversed()
        .thenComparing(Drink::getName)                      // 默认自然顺序
        .thenComparing(Drink::getPriceCents));

// 处理 null：把 null 放最后
Comparator<Drink> byNameNullSafe = Comparator.comparing(
        Drink::getName, Comparator.nullsLast(String::compareTo));

// stream sorted 不修改原列表
List<Drink> sortedMenu = menu.stream()
        .sorted(Comparator.comparingLong(Drink::getPriceCents).reversed())
        .toList();
```

- 比较器返回负数表示第一个小、0 相等、正数表示第一个大；**不要用 `a - b` 比较 `long` 或减可能溢出的值**，用 `Long.compare(a, b)` / `Comparator.comparingLong`。

## 8. 并行流（`parallelStream`）与 Stream 的坑

```java
long total = orders.parallelStream()
        .flatMap(o -> o.items().stream())
        .mapToLong(OrderItem::subtotalCents)
        .sum();                               // 分治：ForkJoinPool.commonPool 拆分并行计算再合并
```

**什么时候能用？**

- 数据量大（至少上万）、计算纯 CPU 且无共享可变状态、每个元素处理成本较高、不需要保序（或正确处理顺序）；
- **不要用**：数据量小（拆分/合并开销更大）、有 IO 阻塞（commonPool 默认线程数 = CPU 核数 - 1，IO 阻塞会拖垮整个应用里其他并行流）、依赖顺序/共享可变状态（如往 `ArrayList` 里 `add` 会有线程安全问题）；
- 并行流里对共享变量累加是错的：
  ```java
  long[] sum = {0};                         // ❌ 竞态条件
  // 用 reduce 或专用 Collector，别做共享可变累加
  ```
- **Stream 常见坑汇总**：

| 坑 | 说明 | 正确做法 |
| :--- | :--- | :--- |
| 流重复使用 | `Stream s = list.stream(); s.count(); s.count();` 第二次抛 `IllegalStateException` | 需要两次就从源重新创建流 |
| `Collectors.toMap` 重复 Key | 抛 `IllegalStateException: Duplicate key` | 传第三个参数合并函数 `(a,b)->b` |
| `Collectors.toMap` 的 Value 为 null | 抛 `NullPointerException`（内部 `Map.merge` 不接受 null 值） | 过滤掉/自己循环 `HashMap.put` |
| 用 `peek` 改元素/做业务 | `peek` 只用于调试，终端操作可能短路/剪枝导致不执行 | 用 `map` 转换 |
| `sorted()` 里元素为 null | NPE | `Comparator.nullsLast(...)` 或先 filter |
| `Stream.toList()` 后 add | Java 16 的 `toList()` 返回不可变列表 | 需修改用 `new ArrayList<>(stream.toList())` |
| 在 `forEach` 里修改原集合 | 可能 `ConcurrentModificationException` | 先 collect 再修改，或在流外操作 |
| 大集合循环里创建多重 Stream | 嵌套 stream 可读性差、开销高 | 适当拆成多步/用 forEach 简单场景也可直接用 for |
| 用 Stream 处理只有 1~2 个元素 | 可读性反降 | 直接 for/if 更清晰；工具服务于可读性 |

## 9. 项目代码实战：经营日报 `SalesReport`

```java
package com.milktea.planet.stream;

import com.milktea.planet.model.*;

import java.util.*;
import java.util.stream.*;

public class SalesReport {

    record OrderItem(String drinkName, String category, long unitPriceCents, int quantity) {
        long subtotalCents() { return unitPriceCents * quantity; }
    }

    record Order(long id, String memberPhone, String status, List<OrderItem> items) {}

    public static void main(String[] args) {
        List<Order> orders = List.of(
            new Order(1001L, "13800000001", "PAID", List.of(
                new OrderItem("波霸奶茶", "奶茶", 1550L, 2),
                new OrderItem("满杯柠檬茶", "果茶", 1200L, 1))),
            new Order(1002L, "13800000002", "PAID", List.of(
                new OrderItem("生椰拿铁", "咖啡", 1800L, 1),
                new OrderItem("波霸奶茶", "奶茶", 1550L, 1))),
            new Order(1003L, "13800000001", "CANCELLED", List.of(
                new OrderItem("生椰拿铁", "咖啡", 1800L, 3))),
            new Order(1004L, "13800000003", "PAID", List.of(
                new OrderItem("满杯柠檬茶", "果茶", 1200L, 2),
                new OrderItem("生椰拿铁", "咖啡", 1800L, 2)))
        );

        // 1. 已支付订单的所有订单项
        List<OrderItem> paidItems = orders.stream()
                .filter(o -> "PAID".equals(o.status()))
                .flatMap(o -> o.items().stream())
                .toList();

        // 2. 总营收
        long totalCents = paidItems.stream().mapToLong(OrderItem::subtotalCents).sum();

        // 3. 各分类营收（按金额降序输出）
        System.out.println("===== 各分类营收 =====");
        Map<String, Long> byCategory = paidItems.stream()
                .collect(Collectors.groupingBy(
                        OrderItem::category,
                        Collectors.summingLong(OrderItem::subtotalCents)));
        byCategory.entrySet().stream()
                .sorted(Map.Entry.<String, Long>comparingByValue().reversed())
                .forEach(e -> System.out.printf("  %s：¥%.2f%n", e.getKey(), e.getValue() / 100.0));

        // 4. 畅销饮品 TOP 3（按销量）
        System.out.println("===== 畅销榜 TOP 3 =====");
        List<String> top = paidItems.stream()
                .collect(Collectors.groupingBy(
                        OrderItem::drinkName,
                        Collectors.summingInt(OrderItem::quantity)))
                .entrySet().stream()
                .sorted(Map.Entry.<String, Integer>comparingByValue().reversed()
                        .thenComparing(Map.Entry.comparingByKey()))
                .limit(3)
                .map(e -> e.getKey() + " × " + e.getValue() + " 杯")
                .toList();
        top.forEach(s -> System.out.println("  " + s));

        // 5. 每笔已支付订单金额与是否“大单”分区（>= 5000 分，即 ¥50）
        Map<Boolean, List<Long>> vipPartition = orders.stream()
                .filter(o -> "PAID".equals(o.status()))
                .collect(Collectors.partitioningBy(
                        o -> o.items().stream().mapToLong(OrderItem::subtotalCents).sum() >= 5000,
                        Collectors.mapping(
                                o -> o.items().stream().mapToLong(OrderItem::subtotalCents).sum(),
                                Collectors.toList())));

        System.out.println("===== 经营简报 =====");
        System.out.printf("总营收：¥%.2f%n", totalCents / 100.0);
        System.out.printf("大单（≥¥50）笔数：%d，普通单笔数：%d%n",
                vipPartition.getOrDefault(true, List.of()).size(),
                vipPartition.getOrDefault(false, List.of()).size());
        System.out.printf("客单价：¥%.2f%n",
                totalCents / 100.0 / orders.stream().filter(o -> "PAID".equals(o.status())).count());

        // 6. 高价饮品清单（价格 > 1500 分，按价格降序，作为推荐位候选）
        List<Drink> premium = List.of(
                new MilkTea("波霸奶茶", 1550L),
                new FruitTea("满杯柠檬茶", 1200L),
                new Coffee("生椰拿铁", 1800L)
        ).stream()
                .filter(d -> d.getPriceCents() > 1500)
                .sorted(Comparator.comparingLong(Drink::getPriceCents).reversed())
                .toList();
        System.out.println("高价推荐位：" + premium.stream().map(Drink::getName).collect(Collectors.joining(" / ")));
    }
}
```

**预期输出**：

```text
===== 各分类营收 =====
  咖啡：¥54.00
  奶茶：¥46.50
  果茶：¥36.00
===== 畅销榜 TOP 3 =====
  波霸奶茶 × 3 杯
  满杯柠檬茶 × 3 杯
  生椰拿铁 × 3 杯
===== 经营简报 =====
总营收：¥136.50
大单（≥¥50）笔数：1，普通单笔数：2
客单价：¥45.50
高价推荐位：生椰拿铁 / 波霸奶茶
```

## 10. 本课踩坑速查

| 现象 / 坑 | 原因 | 解决 |
| :--- | :--- | :--- |
| Lambda 里引用的局部变量编译报错 | 变量被重新赋值，非 effectively final | 拷贝到新 final 变量或改成参数 |
| Lambda 里 `this` 行为不对 | Lambda 的 `this` 是外围实例 | 需要匿名类 `this` 时才用匿名类 |
| `stream has already been operated upon or closed` | 流被重复使用 | 从数据源重新 `.stream()` |
| 写了 filter 没效果 | 没有终端操作（惰性） | 加 `collect/toList/forEach/count` |
| `toMap` 抛 Duplicate key | Key 重复且没给 merge 函数 | 加 `(old, new) -> new` 或先 distinct/groupingBy |
| `toMap` 抛 NPE | Value 为 null | 过滤 null 或改用循环/自定义收集 |
| `toList()` 后 `add` 抛 `UnsupportedOperationException` | `Stream.toList()` 不可变 | `collect(Collectors.toCollection(ArrayList::new))` |
| `filter` 里 `==` 比字符串偶尔出错 | 引用比较 | 用 `.equals` 或 `Objects.equals` |
| `parallelStream` 结果偶尔不对 | 共享可变状态竞态 / 用了非线程安全集合 | 用 reduce/collect；不要共享可变累加 |
| `parallelStream` 里调慢 IO 接口拖慢全站 | 共享 `ForkJoinPool.commonPool` | 改用自定义线程池 + CompletableFuture / 虚拟线程 |
| 排序 Comparator 用 `a - b` 溢出 | int 相减可能溢出；long 直接返回 int 编译失败 | `Integer.compare` / `Comparator.comparingLong` |

## 11. 本课小结与思考

- Lambda = 函数式接口的匿名实现；只能捕获 effectively final 局部变量；`this` 是外围对象。
- 四大函数式接口：`Function`、`Predicate`、`Consumer`、`Supplier`；方法引用 `类::方法`、`对象::方法`、`类::new` 简化代码。
- Stream 三段式：源 → 中间操作（惰性、返回流）→ 终端操作（触发执行）；一次性、不改源。
- `flatMap` 摊平；`collect(groupingBy + 下游聚合)` 是业务统计大杀器；数值流（`mapToLong`）避免装箱；`Optional` 表达"可能没有"。
- 并行流适合大数据量纯 CPU 计算；IO 密集和共享状态场景不要用。

**课后思考题**：

1. `list.stream().filter(条件).count()` 写完后 `list` 本身变了吗？→ 没变，Stream 不修改数据源。
2. 下面代码输出什么？`Stream.of("a", "b", "c").peek(System.out::println).map(String::toUpperCase).collect(Collectors.toList())` → 先依次打印 `a`、`b`、`c`，再返回列表 `[A, B, C]`。`collect` 是终端操作，会遍历每个元素；`peek` 本身只是中间操作（惰性），且仅用于调试，不要依赖它在某些优化场景下一定执行（例如 JDK 9+ 对 `count()` 在可确定大小时可能跳过流水线）。
3. 用一行代码把 `List<Order>` 中所有已支付订单的订单项饮品名去重后按名称排序输出：→ `orders.stream().filter(o -> o.status().equals("PAID")).flatMap(o -> o.items().stream()).map(OrderItem::drinkName).distinct().sorted().forEach(System.out::println);`
4. `Collectors.groupingBy(OrderItem::category, Collectors.summingLong(OrderItem::subtotalCents))` 返回什么类型？Key 和 Value 分别是什么？→ `Map<String, Long>`；Key 是分类名，Value 是该分类的销售额合计（分）。
5. `Optional.of(null)` 会怎样？`Optional.ofNullable(null).orElseGet(() -> { System.out.println("构造"); return "x"; })` 会打印吗？→ `of(null)` 抛 NPE；会打印"构造"，因为值为空才调用 Supplier。

---

> 🧭 [返回总目录](../README.md) · [返回模块导读](README.md)
