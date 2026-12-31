package com.milktea.planet.service.impl;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.milktea.planet.dto.UpdateStockRequest;
import com.milktea.planet.dto.DrinkVO;
import com.milktea.planet.entity.Drink;
import com.milktea.planet.exception.BusinessException;
import com.milktea.planet.mapper.DrinkMapper;
import com.milktea.planet.service.DrinkCacheEvictor;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;
import org.springframework.data.redis.core.StringRedisTemplate;
import org.springframework.transaction.support.TransactionSynchronization;
import org.springframework.transaction.support.TransactionSynchronizationManager;

import java.util.List;
import java.util.Set;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.mockito.ArgumentMatchers.anyCollection;
import static org.mockito.ArgumentMatchers.anyInt;
import static org.mockito.ArgumentMatchers.anyLong;
import static org.mockito.Mockito.mock;
import static org.mockito.Mockito.never;
import static org.mockito.Mockito.verify;
import static org.mockito.Mockito.verifyNoInteractions;
import static org.mockito.Mockito.when;

class DrinkServiceImplTest {

    private final DrinkMapper drinkMapper = mock(DrinkMapper.class);
    private final StringRedisTemplate redis = mock(StringRedisTemplate.class);
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final DrinkCacheEvictor evictor = new DrinkCacheEvictor(redis);
    private final DrinkServiceImpl service = new DrinkServiceImpl(drinkMapper, redis, objectMapper, evictor);

    @AfterEach
    void cleanTransactionState() {
        if (TransactionSynchronizationManager.isSynchronizationActive()) {
            TransactionSynchronizationManager.clearSynchronization();
        }
        TransactionSynchronizationManager.setActualTransactionActive(false);
    }

    private Drink drink(long id, int stock) {
        Drink d = new Drink();
        d.setId(id);
        d.setName("波霸奶茶");
        d.setCategory("MILK_TEA");
        d.setPriceCents(1550L);
        d.setStock(stock);
        d.setOnSale(1);
        return d;
    }

    @Test
    void updateStockEvictsCacheOnlyAfterCommit() {
        when(drinkMapper.updateStockSet(1L, 50)).thenReturn(1);
        when(drinkMapper.selectById(1L)).thenReturn(drink(1L, 50));

        TransactionSynchronizationManager.setActualTransactionActive(true);
        TransactionSynchronizationManager.initSynchronization();

        DrinkVO vo = service.updateStock(1L, new UpdateStockRequest(50));

        assertEquals(50, vo.stock());
        // 事务尚未提交，缓存不应被提前删除
        verify(redis, never()).delete(anyCollection());

        List<TransactionSynchronization> syncs = TransactionSynchronizationManager.getSynchronizations();
        syncs.forEach(TransactionSynchronization::afterCommit);

        verify(redis).delete(Set.of("milktea:drink:1"));
    }

    @Test
    void updateStockMissingDrinkThrowsAndDoesNotEvict() {
        when(drinkMapper.updateStockSet(99L, 10)).thenReturn(0);

        assertThrows(BusinessException.class, () -> service.updateStock(99L, new UpdateStockRequest(10)));
        verify(redis, never()).delete(anyCollection());
    }
}
