package com.milktea.planet;

import org.mybatis.spring.annotation.MapperScan;
import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.boot.context.properties.ConfigurationPropertiesScan;
import org.springframework.scheduling.annotation.EnableAsync;
import org.springframework.scheduling.annotation.EnableScheduling;

@SpringBootApplication
@MapperScan("com.milktea.planet.mapper")
@ConfigurationPropertiesScan("com.milktea.planet.properties")
@EnableScheduling
@EnableAsync
public class MilkTeaPlanetApplication {

    public static void main(String[] args) {
        SpringApplication.run(MilkTeaPlanetApplication.class, args);
    }
}
