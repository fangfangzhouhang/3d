#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include "motion.h"
#include "safety.h"
#include "tim.h"
#include "devices.h"
#include "motion_config.h"
GPIO_TypeDef gpio_a, gpio_b, gpio_c, gpio_f, gpio_h;
static TIM_TypeDef ta,tb,tc;
TIM_HandleTypeDef htim3={&ta},htim4={&tb},htim5={&tc};
static uint32_t tick,irq;
uint32_t __get_PRIMASK(void) {return irq;}
void __set_PRIMASK(uint32_t mask) {irq=mask;}
void __disable_irq(void) {irq=1;}
void __DMB(void) {}
void HAL_NVIC_ClearPendingIRQ(IRQn_Type n) {(void)n;}
uint32_t HAL_GetTick(void) {return tick;}
DevicesResult_t Devices_AllSafe(void){return DEVICES_SAFE_OUTPUT_APPLIED;}
void Devices_ClearFluidFault(void){}
static void sense(int on){gpio_c.IDR=on?0u:GPIO_PIN_3;}
static void up(int on){gpio_b.IDR=on?GPIO_PIN_11:0u;}
static void edges(int n){while(n--)Motion_OnTimerElapsed(&htim5);}
static unsigned done(void){MotionStatus_t s;assert(Motion_GetStatus(MOTION_Z,&s));return s.completed_pulses;}
static void setup(void){
  ta.PSC=tb.PSC=tc.PSC=MOTION_TIMER_PRESCALER;
  gpio_a.OTYPER=gpio_b.OTYPER=gpio_c.OTYPER=0xffff;
  gpio_c.PUPDR=1u<<6;gpio_b.PUPDR=(2u<<20)|(2u<<22);sense(0);
  assert(Motion_Init()==MOTION_OK);Safety_Init(true);Safety_Service(tick);
  assert(!Safety_AuthorizeMotion() && Motion_StartAxis(MOTION_Z,1,MOTION_UP)!=MOTION_OK);
  tick=UINT32_MAX-87;sense(1);assert(!Safety_MotorPower().present);tick+=72;assert(!Safety_AuthorizeMotion());
  sense(0);Safety_Service(tick);sense(1);Safety_Service(tick);
  tick+=99;assert(!Safety_AuthorizeMotion());tick++;assert(Safety_AuthorizeMotion());
  assert(Motion_StartBoundedDown(1,1,0,1)==MOTION_Z_REFERENCE);
  Safety_DisarmMotion();assert(Safety_AuthorizeMotion());assert(Motion_StartAxis(MOTION_Z,17,MOTION_UP)==MOTION_OK);
  edges(34);assert(done()==17);assert(!Motion_IsBusy(MOTION_Z));assert(!Safety_IsExecuting());
}
int main(int argc,char **argv){
  assert(argc==4);int mode=atoi(argv[1]),cut=atoi(argv[2]),service=atoi(argv[3]);setup();
  assert(Safety_AuthorizeMotion());
  if(mode==4){
    sense(0);assert(!Safety_MotorPower().present);sense(1);Safety_Service(tick);tick+=100;Safety_Service(tick);
    assert(Safety_CheckMotionPermit()==SAFETY_PERMIT_BLOCKED);
    assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(1,17,0,17)==MOTION_Z_REFERENCE);
  }else if(mode==5){
    assert(Motion_StartXY(19,MOTION_FWD,21,MOTION_REV)==MOTION_OK);
    Motion_OnTimerElapsed(&htim3);Motion_OnTimerElapsed(&htim4);sense(0);Motion_OnTimerElapsed(&htim4);
    assert(!Motion_IsBusy(MOTION_X) && !Motion_IsBusy(MOTION_Y));assert(Safety_GetStatus().state==SAFETY_FAULT_LATCHED);
    assert(!(ta.CR1 & TIM_CR1_CEN) && !(tb.CR1 & TIM_CR1_CEN));
  }else{
    assert(Motion_StartAxis(MOTION_Z,1,MOTION_DOWN)!=MOTION_OK);Safety_DisarmMotion();
    assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(8,17,10,8)!=MOTION_OK);Safety_DisarmMotion();
    assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(7,17,10,6)!=MOTION_OK);Safety_DisarmMotion();
    assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(7,17,10,7)==MOTION_OK);
    edges(cut);if(mode&1)up(1);if(mode&2)sense(0);
    if(service)Safety_Service(tick);else edges(1);
    if(mode){
      assert(!Motion_IsBusy(MOTION_Z));assert(!(tc.CR1&TIM_CR1_CEN));assert(Safety_GetStatus().state==SAFETY_FAULT_LATCHED);
      if(mode&1)assert(Safety_GetStatus().faults&SAFETY_FAULT_Z_LIMIT_UP);
      if(mode&2)assert((Safety_GetStatus().faults&SAFETY_FAULT_MOTOR_POWER) && Safety_MotorPower().losses==1);
      unsigned n=done();edges(50);assert(done()==n);assert(!Safety_AuthorizeMotion());assert(!Safety_ClearFaults());
      up(0);sense(1);Safety_Service(tick);tick+=101;Safety_Service(tick);assert(!Safety_AuthorizeMotion());
      assert(Safety_ConfirmFaults());assert(Safety_ClearFaults());assert(Safety_CheckMotionPermit()==SAFETY_PERMIT_BLOCKED);
      assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(1,1,0,1)==MOTION_Z_REFERENCE);
    }else{edges(14);assert(done()==7);assert(!Motion_IsBusy(MOTION_Z));assert(Safety_AuthorizeMotion());assert(Motion_StartBoundedDown(1,11,0,1)==MOTION_Z_REFERENCE);}
  }
  assert(irq==0);printf("{\"mode\":%d,\"cut\":%d,\"service\":%d,\"zSent\":%u,\"loss\":%u}\n",mode,cut,service,done(),Safety_MotorPower().losses);
}
