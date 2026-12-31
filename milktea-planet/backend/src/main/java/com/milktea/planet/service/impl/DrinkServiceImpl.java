package com.milktea.planet.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.common.ErrorCode;
import com.milktea.planet.dto.CreateDrinkRequest;
import com.milktea.planet.dto.DrinkVO;
import com.milktea.planet.dto.UpdateStockRequest;
import com.milktea.planet.entity.Drink;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.DrinkMapper;
import com.milktea.planet.service.DrinkCacheEvictor;
import com.milktea.planet.service.DrinkService;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.stereotype.Service;
import org.springframework.transaction.annotation.Transactional;

import java.time.Duration;
import java.util.List;
import java.util.concurrent.ThreadLocalRandom;

@Service
public class DrinkServiceImpl implements DrinkService {

    private static final Logger log = LoggerFactory.getLogger(DrinkServiceImpl.class);
    private static final String DRINK_KEY_PREFIX = DrinkCacheEvictor.DRINK_KEY_PREFIX;
    private static final Duration NORMAL_TTL = Duration.ofMinutes(30);
    private static final Duration EMPTY_TTL = Duration.ofSeconds(60);

    private final DrinkMapper drinkMapper;
    private final StringRedisTemplate redis;
    private final ObjectMapper objectMapper;
    private final DrinkCacheEvictor cacheEvictor;

    public DrinkServiceImpl(DrinkMapper drinkMapper, StringRedisTemplate redis,
                            ObjectMapper objectMapper, DrinkCacheEvictor cacheEvictor) {
        this.drinkMapper = drinkMapper;
        this.redis = redis;
        this.objectMapper = objectMapper;
        this.cacheEvictor = cacheEvictor;
    }

    @Override
    public List<DrinkVO> listOnSale(String keyword, String category) {
        return drinkMapper.selectOnSale(keyword, category).stream().map(DrinkVO::from).toList();
    }

    /** Cache-Aside 读路径：Redis 不可用时自动回退数据库，不影响主流程 */
    @Override
    public DrinkVO getById(Long id) {
        if (id == null || id <= 0) {
            throw new BusinessException(ErrorCode.BAD_REQUEST, "饮品 ID 不合法");
        }
        String key = DRINK_KEY_PREFIX + id;

        String cached = null;
        try {
            cached = redis.opsForValue().get(key);
        } catch (Exception e) {
            log.warn("Redis 读取失败，回退数据库：{}", e.getMessage());
        }
        if (cached != null) {
            if (cached.isEmpty()) {
                throw new BusinessException(ErrorCode.NOT_FOUND, "饮品不存在：" + id);
            }
            try {
                return objectMapper.readValue(cached, DrinkVO.class);
            } catch (Exception e) {
                log.warn("缓存反序列化失败，回查数据库：{}", e.getMessage());
            }
        }

        Drink drink = drinkMapper.selectById(id);
        if (drink == null) {
            try {
                redis.opsForValue().set(key, "", EMPTY_TTL);       // 空值缓存，防穿透
            } catch (Exception ignored) {
            }
            throw new BusinessException(ErrorCode.NOT_FOUND, "饮品不存在：" + id);
        }

        DrinkVO vo = DrinkVO.from(drink);
        try {
            Duration ttl = NORMAL_TTL.plusSeconds(ThreadLocalRandom.current().nextInt(300));  // TTL 抖动，防雪崩
            redis.opsForValue().set(key, objectMapper.writeValueAsString(vo), ttl);
        } catch (Exception e) {
            log.warn("写入缓存失败：{}", e.getMessage());
        }
        return vo;
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public DrinkVO createDrink(CreateDrinkRequest request) {
        Drink drink = new Drink();
        drink.setName(request.name().trim());
        drink.setCategory(request.category());
        drink.setPriceCents(request.priceCents());
        drink.setStock(request.stock());
        drink.setOnSale(1);
        drinkMapper.insert(drink);
        return DrinkVO.from(drink);
    }

    @Override
    @Transactional(rollbackFor = Exception.class)
    public DrinkVO updateStock(Long id, UpdateStockRequest request) {
        int updated = drinkMapper.updateStockSet(id, request.stock());
        if (updated == 0) {
            throw new BusinessException(ErrorCode.NOT_FOUND, "饮品不存在：" + id);
        }
        cacheEvictor.evict(id);   // 事务提交后删除缓存，避免并发回填旧库存
        return DrinkVO.from(drinkMapper.selectById(id));
    }
}
