-- MySQL dump 10.13  Distrib 8.0.40, for macos11.7 (x86_64)
--
-- Host: 127.0.0.1    Database: meduses
-- ------------------------------------------------------
-- Server version	8.0.40

/*!40101 SET @OLD_CHARACTER_SET_CLIENT=@@CHARACTER_SET_CLIENT */;
/*!40101 SET @OLD_CHARACTER_SET_RESULTS=@@CHARACTER_SET_RESULTS */;
/*!40101 SET @OLD_COLLATION_CONNECTION=@@COLLATION_CONNECTION */;
/*!50503 SET NAMES utf8mb4 */;
/*!40103 SET @OLD_TIME_ZONE=@@TIME_ZONE */;
/*!40103 SET TIME_ZONE='+00:00' */;
/*!40014 SET @OLD_UNIQUE_CHECKS=@@UNIQUE_CHECKS, UNIQUE_CHECKS=0 */;
/*!40014 SET @OLD_FOREIGN_KEY_CHECKS=@@FOREIGN_KEY_CHECKS, FOREIGN_KEY_CHECKS=0 */;
/*!40101 SET @OLD_SQL_MODE=@@SQL_MODE, SQL_MODE='NO_AUTO_VALUE_ON_ZERO' */;
/*!40111 SET @OLD_SQL_NOTES=@@SQL_NOTES, SQL_NOTES=0 */;

--
-- Table structure for table `Observation`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `Observation` (
  `record_id` varchar(100) NOT NULL,
  `fieldwork_id` varchar(100) DEFAULT NULL,
  `fieldwork_year` int DEFAULT NULL,
  `fieldwork_month` int DEFAULT NULL,
  `fieldwork_day` int DEFAULT NULL,
  `presence_absence` tinyint DEFAULT NULL,
  `worms_id` varchar(100) DEFAULT NULL,
  `station_id` varchar(100) DEFAULT NULL,
  `project_id` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`record_id`),
  KEY `project_id` (`project_id`),
  KEY `idx_year` (`fieldwork_year`),
  KEY `idx_species` (`worms_id`),
  KEY `idx_obs_station_year_month` (`station_id`,`fieldwork_year`,`fieldwork_month`),
  CONSTRAINT `observation_ibfk_1` FOREIGN KEY (`worms_id`) REFERENCES `Taxonomie` (`worms_id`),
  CONSTRAINT `observation_ibfk_2` FOREIGN KEY (`station_id`) REFERENCES `Station` (`station_id`),
  CONSTRAINT `observation_ibfk_3` FOREIGN KEY (`project_id`) REFERENCES `Projet` (`project_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `Projet`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `Projet` (
  `project_id` varchar(100) NOT NULL,
  `project_name` varchar(255) DEFAULT NULL,
  `source` varchar(100) DEFAULT NULL,
  `record_origin` varchar(100) DEFAULT NULL,
  `license` varchar(50) DEFAULT NULL,
  `beginning_date` int DEFAULT NULL,
  `end_date` int DEFAULT NULL,
  PRIMARY KEY (`project_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `station`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `station` (
  `station_id` varchar(100) NOT NULL,
  `latitude` decimal(10,7) NOT NULL,
  `longitude` decimal(10,7) NOT NULL,
  `ecoregion` varchar(150) DEFAULT NULL,
  `h3_res0` varchar(20) DEFAULT NULL,
  `h3_res1` varchar(20) DEFAULT NULL,
  `h3_res2` varchar(20) DEFAULT NULL,
  `h3_res3` varchar(20) DEFAULT NULL,
  `h3_res4` varchar(20) DEFAULT NULL,
  `h3_res5` varchar(20) DEFAULT NULL,
  `h3_res6` varchar(20) DEFAULT NULL,
  `h3_res7` varchar(20) DEFAULT NULL,
  `h3_res8` varchar(20) DEFAULT NULL,
  `h3_res9` varchar(20) DEFAULT NULL,
  PRIMARY KEY (`station_id`),
  KEY `idx_station_h3_res5` (`h3_res5`),
  KEY `idx_station_h3_res6` (`h3_res6`),
  KEY `idx_station_h3_res7` (`h3_res7`),
  KEY `idx_station_h3_res8` (`h3_res8`),
  KEY `idx_station_h3_res3` (`h3_res3`),
  KEY `idx_station_h3_res4` (`h3_res4`),
  KEY `idx_station_h3_res9` (`h3_res9`),
  KEY `idx_station_h3_res0` (`h3_res0`),
  KEY `idx_station_h3_res1` (`h3_res1`),
  KEY `idx_station_h3_res2` (`h3_res2`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;

--
-- Table structure for table `Taxonomie`
--

/*!40101 SET @saved_cs_client     = @@character_set_client */;
/*!50503 SET character_set_client = utf8mb4 */;
CREATE TABLE IF NOT EXISTS `Taxonomie` (
  `worms_id` varchar(100) NOT NULL,
  `worms_phylum` varchar(100) DEFAULT NULL,
  `worms_class` varchar(100) DEFAULT NULL,
  `worms_order` varchar(100) DEFAULT NULL,
  `worms_family` varchar(100) DEFAULT NULL,
  `worms_genus` varchar(100) DEFAULT NULL,
  `worms_species` varchar(150) DEFAULT NULL,
  PRIMARY KEY (`worms_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
/*!40101 SET character_set_client = @saved_cs_client */;
/*!40103 SET TIME_ZONE=@OLD_TIME_ZONE */;

/*!40101 SET SQL_MODE=@OLD_SQL_MODE */;
/*!40014 SET FOREIGN_KEY_CHECKS=@OLD_FOREIGN_KEY_CHECKS */;
/*!40014 SET UNIQUE_CHECKS=@OLD_UNIQUE_CHECKS */;
/*!40101 SET CHARACTER_SET_CLIENT=@OLD_CHARACTER_SET_CLIENT */;
/*!40101 SET CHARACTER_SET_RESULTS=@OLD_CHARACTER_SET_RESULTS */;
/*!40101 SET COLLATION_CONNECTION=@OLD_COLLATION_CONNECTION */;
/*!40111 SET SQL_NOTES=@OLD_SQL_NOTES */;

-- Dump completed on 2026-11-24 10:54:02
