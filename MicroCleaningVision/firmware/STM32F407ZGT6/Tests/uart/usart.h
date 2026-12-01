#ifndef MCV_TEST_USART_H
#define MCV_TEST_USART_H

#include <stdint.h>

typedef enum { HAL_OK, HAL_ERROR, HAL_BUSY } HAL_StatusTypeDef;
typedef enum { HAL_DMA_STATE_READY, HAL_DMA_STATE_BUSY, HAL_DMA_STATE_ABORT } HAL_DMA_StateTypeDef;

typedef struct {
  uint32_t CR;
  uint32_t NDTR;
} DMA_Stream_TypeDef;

typedef struct {
  DMA_Stream_TypeDef *Instance;
  HAL_DMA_StateTypeDef State;
  uint32_t flags;
} DMA_HandleTypeDef;

typedef struct {
  uint32_t SR;
  uint32_t CR3;
} USART_TypeDef;

typedef struct {
  USART_TypeDef *Instance;
  DMA_HandleTypeDef *hdmarx;
  DMA_HandleTypeDef *hdmatx;
  uint32_t RxState;
  uint32_t gState;
  uint32_t ErrorCode;
} UART_HandleTypeDef;

#define HAL_UART_STATE_READY 0U
#define HAL_UART_STATE_BUSY_RX 1U
#define HAL_UART_STATE_BUSY_TX 2U
#define HAL_UART_ERROR_DMA 16U
#define USART_CR3_EIE 1U
#define USART_CR3_DMAR 2U
#define USART_CR3_DMAT 4U
#define USART_SR_ORE 1U
#define USART_SR_FE 2U
#define USART_SR_NE 4U
#define USART_SR_PE 8U
#define DMA_SxCR_EN 1U
#define TEST_DMA_HT 1U
#define TEST_DMA_TC 2U

#define __HAL_DMA_GET_HT_FLAG_INDEX(dma) TEST_DMA_HT
#define __HAL_DMA_GET_TC_FLAG_INDEX(dma) TEST_DMA_TC
#define __HAL_DMA_GET_FLAG(dma, flag) ((dma)->flags & (flag))
#define __HAL_DMA_GET_COUNTER(dma) ((dma)->Instance->NDTR)

extern UART_HandleTypeDef huart3;

uint32_t HAL_GetTick(void);
uint32_t __get_PRIMASK(void);
uint32_t __get_IPSR(void);
void __disable_irq(void);
void __set_PRIMASK(uint32_t state);
void __DMB(void);
HAL_DMA_StateTypeDef HAL_DMA_GetState(DMA_HandleTypeDef *dma);
HAL_StatusTypeDef HAL_DMA_Abort_IT(DMA_HandleTypeDef *dma);
HAL_StatusTypeDef HAL_UARTEx_ReceiveToIdle_DMA(UART_HandleTypeDef *uart, uint8_t *data, uint16_t size);
HAL_StatusTypeDef HAL_UART_AbortReceive_IT(UART_HandleTypeDef *uart);
HAL_StatusTypeDef HAL_UART_AbortTransmit_IT(UART_HandleTypeDef *uart);
HAL_StatusTypeDef HAL_UART_Transmit_DMA(UART_HandleTypeDef *uart, uint8_t *data, uint16_t size);
uint32_t HAL_UART_GetError(UART_HandleTypeDef *uart);
void HAL_UARTEx_RxEventCallback(UART_HandleTypeDef *uart, uint16_t size);
void HAL_UART_TxCpltCallback(UART_HandleTypeDef *uart);
void HAL_UART_ErrorCallback(UART_HandleTypeDef *uart);

#endif
